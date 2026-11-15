"""Bounded canonical JSON, atomic project feedback and strict version binding."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import weakref
import time
import uuid
from email.parser import BytesParser
from email.policy import default

PROJECT = 'light-novel'
ORIGIN = 'https://rr-light-novel.invalid:9419'
SOCKET = '/run/rr-projects/light-novel/browser.sock'
MAX_BODY = 2 * 1024 * 1024 + 32768
HEX = re.compile(r'[a-f0-9]{64}\Z')

class Refused(Exception):
    def __init__(self, status=400, code='invalid_request'):
        self.status, self.code = status, code

def check(value, status=400, code='invalid_request'):
    if not value:
        raise Refused(status, code)

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')

def digest(value):
    return hashlib.sha256(value).hexdigest()

def loads(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            check(key not in result)
            result[key] = value
        return result
    def invalid(_):
        raise Refused()
    try:
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_float=invalid, parse_constant=invalid)
        canonical(result)  # Also rejects unpaired surrogates.
        return result
    except (ValueError, UnicodeError, RecursionError):
        raise Refused() from None

def uuid_ok(value):
    try:
        return type(value) is str and str(uuid.UUID(value)) == value
    except ValueError:
        return False

def safe_path(value):
    return (type(value) is str and value.startswith('/') and len(value) <= 1024
            and all(33 <= ord(c) < 127 for c in value)
            and not any(c in value for c in ('?', '#', '%', '\\', '..')))

def identity(info):
    return (info.st_dev, info.st_ino, info.st_uid, info.st_gid,
            stat.S_IMODE(info.st_mode), stat.S_IFMT(info.st_mode))

class Directory:
    """Open every ancestor without following links and retain descriptor anchors."""
    def __init__(self, path, create=False):
        path = Path(path).absolute()
        check('..' not in path.parts, 503, 'unsafe_path')
        self.fds, self.names, self.identities = [], [], []
        try:
            fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            self.fds.append(fd); self.identities.append(identity(os.fstat(fd)))
            for index, name in enumerate(path.parts[1:]):
                if create and index == len(path.parts)-2:
                    try:
                        os.mkdir(name, 0o700, dir_fd=self.fd)
                    except FileExistsError:
                        pass
                fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                             dir_fd=self.fd)
                self.names.append(name); self.fds.append(fd)
                self.identities.append(identity(os.fstat(fd)))
            self.validate()
        except OSError:
            self.close()
            raise Refused(503, 'directory_unavailable') from None
        except BaseException:
            self.close()
            raise

    @property
    def fd(self):
        return self.fds[-1]

    def validate(self):
        for index, fd in enumerate(self.fds):
            check(identity(os.fstat(fd)) == self.identities[index], 503, 'directory_changed')
            if index:
                check(identity(os.stat(self.names[index-1], dir_fd=self.fds[index-1],
                                       follow_symlinks=False)) == self.identities[index],
                      503, 'directory_changed')

    def close(self):
        for fd in reversed(self.fds):
            os.close(fd)
        self.fds.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

def plain_file(path, maximum):
    path = Path(path).absolute()
    with Directory(path.parent) as directory:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                     dir_fd=directory.fd)
        try:
            before = os.fstat(fd)
            check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                  and 0 <= before.st_size <= maximum, 503, 'file_unavailable')
            data = bytearray()
            while len(data) <= maximum:
                chunk = os.read(fd, min(65536, maximum + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            after = os.fstat(fd)
            directory.validate()
            check(identity(before) == identity(after)
                  and (before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                      (after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                  and identity(os.stat(path.name,dir_fd=directory.fd,follow_symlinks=False)) == identity(before)
                  and len(data) == before.st_size and after.st_nlink == 1, 503, 'file_changed')
            return bytes(data)
        finally:
            os.close(fd)

# sqlite3 does not expose its native file descriptor. Serialize local opens and
# witness the newly opened main-database FD before any SQL or result is released.
# Cross-process writers remain serialized by SQLite BEGIN IMMEDIATE.
_SQLITE_OPEN = threading.RLock()

def _fds():
    result = set()
    for name in os.listdir('/proc/self/fd'):
        try:
            fd = int(name); os.fstat(fd)
        except (ValueError, OSError):
            continue
        result.add(fd)
    return result


def multipart(body, content_type):
    check(len(body) <= MAX_BODY, 413, 'feedback_limit')
    check(re.fullmatch(r'multipart/form-data; *boundary=(?:[A-Za-z0-9_-]{1,70}|"[A-Za-z0-9_-]{1,70}")', content_type or ''), 415, 'unsupported_type')
    msg = BytesParser(policy=default).parsebytes(('Content-Type: '+content_type+'\r\nMIME-Version: 1.0\r\n\r\n').encode('ascii') + body)
    check(msg.is_multipart() and not msg.defects)
    fields = {}
    for part in msg.iter_parts():
        name = part.get_param('name', header='content-disposition')
        check(name in ('feedback', 'attachment.0', 'attachment.1') and name not in fields and not part.is_multipart() and not part.defects)
        check(part.get('Content-Transfer-Encoding') is None)
        data = part.get_payload(decode=True)
        check(type(data) is bytes)
        if name == 'feedback':
            check(len(data) <= 16384, 413, 'feedback_limit')
            fields[name] = loads(data)
        else:
            check(0 < len(data) <= 1048576, 413, 'attachment_limit')
            mime = part.get_content_type()
            check(mime in ('text/plain', 'image/png', 'image/jpeg', 'image/webp'), 415, 'unsupported_type')
            if mime == 'text/plain':
                try:
                    data.decode('utf-8')
                except UnicodeError:
                    raise Refused(415, 'unsupported_type') from None
            else:
                # Decode with an existing codec only; unavailable codecs fail closed.
                try:
                    import io
                    from PIL import Image
                    with Image.open(io.BytesIO(data)) as image:
                        check(image.format == {'image/png':'PNG','image/jpeg':'JPEG','image/webp':'WEBP'}[mime]
                              and image.width * image.height <= 25165824, 415, 'unsupported_type')
                        image.verify()
                except (ImportError, OSError, ValueError):
                    raise Refused(415, 'unsupported_type') from None
            fields[name] = (data, mime)
    check('feedback' in fields)
    return fields.pop('feedback'), fields

class Store:
    """Single SQLite authority; body and attachment bytes commit in one transaction."""
    def __init__(self, directory):
        self.directory = Path(directory).absolute()
        self.path = self.directory / 'feedback.sqlite3'
        self.chain = None
        self.dbfd = -1
        try:
            self.chain = Directory(self.directory, create=True)
            st = os.fstat(self.chain.fd)
            check(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700,
                  503, 'store_unavailable')
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            try:
                self.dbfd = os.open('feedback.sqlite3', flags | os.O_CREAT | os.O_EXCL,
                                    0o600, dir_fd=self.chain.fd)
            except FileExistsError:
                self.dbfd = os.open('feedback.sqlite3', flags, dir_fd=self.chain.fd)
            info = os.fstat(self.dbfd)
            check(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                  and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600,
                  503, 'store_unavailable')
            self.db_identity = identity(info)
            self.validate()
            # Finalizer owns only descriptors, never the Store or another task.
            self._cleanup = weakref.finalize(self, Store._release, self.chain, self.dbfd)
            with self.connect() as db:
                # No executescript: its implicit COMMIT would escape the guard.
                db.execute("CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, device TEXT NOT NULL, request TEXT NOT NULL, payload BLOB NOT NULL, sha TEXT NOT NULL, accepted INTEGER NOT NULL, state TEXT NOT NULL, ack BLOB, result BLOB, UNIQUE(device,request))")
                db.execute("CREATE TABLE IF NOT EXISTS attachment(feedback TEXT NOT NULL, id TEXT NOT NULL, mime TEXT NOT NULL, bytes BLOB NOT NULL, PRIMARY KEY(feedback,id))")
        except BaseException:
            if hasattr(self, '_cleanup'):
                self.close()
            else:
                self._release(self.chain, self.dbfd)
            raise

    @staticmethod
    def _release(chain, fd):
        # Closing any same-inode FD can drop process-wide POSIX SQLite locks.
        # Finalizers/explicit close therefore share the transaction guard.
        with _SQLITE_OPEN:
            if fd >= 0:
                os.close(fd)
            if chain is not None:
                chain.close()

    def close(self):
        self._cleanup()

    def validate(self, sqlite_fd=None):
        self.chain.validate()
        for info in (os.fstat(self.dbfd), os.stat('feedback.sqlite3', dir_fd=self.chain.fd,
                                                follow_symlinks=False)):
            check(identity(info) == self.db_identity and info.st_nlink == 1,
                  503, 'database_changed')
        if sqlite_fd is not None:
            info = os.fstat(sqlite_fd)
            check(identity(info) == self.db_identity and info.st_nlink == 1,
                  503, 'database_changed')

    @contextmanager
    def connect(self):
        with _SQLITE_OPEN:
            self.validate()
            before = _fds()
            db = sqlite3.connect(f'file:/proc/self/fd/{self.chain.fd}/feedback.sqlite3?mode=rw',
                                 uri=True, timeout=3)
            try:
                opened = _fds() - before
                regular = [fd for fd in opened if stat.S_ISREG(os.fstat(fd).st_mode)]
                check(len(regular) == 1, 503, 'database_descriptor_unavailable')
                sqlite_fd = regular[0]
                self.validate(sqlite_fd)
                # Authorizer runs before each statement and progress checks also
                # cover cached statements/long queries. A changed path aborts SQL.
                def authorize(*_):
                    try:
                        self.validate(sqlite_fd)
                        return sqlite3.SQLITE_OK
                    except (Refused, OSError):
                        return sqlite3.SQLITE_DENY
                def progress():
                    return 0 if authorize() == sqlite3.SQLITE_OK else 1
                db.set_authorizer(authorize)
                db.set_progress_handler(progress, 1)
                try:
                    db.execute('BEGIN IMMEDIATE')
                    yield db
                    self.validate(sqlite_fd)
                    db.commit()
                    self.validate(sqlite_fd)
                except BaseException:
                    db.set_authorizer(None); db.set_progress_handler(None, 0)
                    db.rollback()
                    raise
            finally:
                db.close()

    def submit(self, device, payload, parts, manifest):
        check(type(payload) is dict and set(payload) == {'schema','client_request_id','project_id','page_path','source','resource','description','expected','actual','steps','submitted_at','attachments'})
        check(type(payload['schema']) is int and payload['schema'] == 1 and payload['project_id'] == PROJECT
              and uuid_ok(payload['client_request_id']) and payload['page_path'] in manifest['page_paths'])
        check(payload['source'] == manifest['source'], 409, 'source_changed')
        check(payload['resource'] in [{k:r[k] for k in ('id','sha256','mode','preview_version')} for r in manifest['resources']], 409, 'resource_changed')
        check(all(type(payload[k]) is str and len(payload[k]) <= 8000 for k in ('description','expected','actual','steps','submitted_at')) and bool(payload['description'].strip()))
        check(re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z', payload['submitted_at']))
        attached = payload['attachments']
        check(type(attached) is list and len(attached) <= 2 and len(attached) == len(parts))
        ids = []
        for index, meta in enumerate(attached):
            check(type(meta) is dict and set(meta) == {'attachment_id','size','sha256'})
            aid = meta['attachment_id']
            check(type(aid) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', aid) and aid not in ids)
            ids.append(aid)
            check('attachment.'+str(index) in parts)
            data, _ = parts['attachment.'+str(index)]
            check(type(meta['size']) is int and meta['size'] == len(data) and meta['sha256'] == digest(data))
        raw = canonical(payload)
        check(len(raw) <= 16384, 413, 'feedback_limit')
        sha = digest(raw)
        with self.connect() as db:
            old = db.execute('SELECT id,sha FROM feedback WHERE device=? AND request=?', (device,payload['client_request_id'])).fetchone()
            if old:
                check(old[1] == sha, 409, 'idempotency_conflict')
                feedback_id, status = old[0], 200
            else:
                feedback_id, status = 'rrfb_'+uuid.uuid4().hex, 201
                db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?,?,NULL,NULL)', (feedback_id,device,payload['client_request_id'],raw,sha,int(time.time()),'pending'))
                for index, aid in enumerate(ids):
                    data,mime = parts['attachment.'+str(index)]
                    db.execute('INSERT INTO attachment VALUES(?,?,?,?)', (feedback_id,aid,mime,data))
        return status, self.get(feedback_id, device)

    def get(self, identity, device=None, by_request=False):
        with self.connect() as db:
            row = db.execute('SELECT id,device,request,payload,sha,accepted,state,ack,result FROM feedback WHERE '+('request=? AND device=?' if by_request else 'id=?'), (identity,device) if by_request else (identity,)).fetchone()
        check(row is not None and (device is None or row[1] == device), 404, 'unknown_feedback')
        return dict(schema=1, project_id=PROJECT, feedback_id=row[0],client_request_id=row[2],revision=1,
                    payload=loads(row[3]),payload_sha256=row[4],accepted_at=row[5],state=row[6],
                    attachments=loads(row[3])['attachments'],ack=loads(row[7]) if row[7] else None,
                    result=loads(row[8]) if row[8] else None)

    def attachment(self, identity, aid, device=None):
        self.get(identity, device)
        with self.connect() as db:
            row = db.execute('SELECT bytes,mime FROM attachment WHERE feedback=? AND id=?', (identity,aid)).fetchone()
        check(row is not None, 404, 'unknown_attachment')
        return row

    def pending(self, limit=20, after=''):
        check(type(limit) is int and 1 <= limit <= 100)
        with self.connect() as db:
            ids = db.execute("SELECT id FROM feedback WHERE state='pending' AND id>? ORDER BY id LIMIT ?", (after,limit)).fetchall()
        return [self.get(row[0]) for row in ids]

    def read(self, identity):
        value = self.get(identity)
        value['attachment_bytes'] = [{**meta, 'base64':base64.b64encode(self.attachment(identity,meta['attachment_id'])[0]).decode('ascii')} for meta in value['attachments']]
        return value

    def ack(self, identity, receipt):
        current = self.read(identity)  # Actual same authoritative bytes, never caller hashes alone.
        expected = {'revision':1, 'payload_sha256':current['payload_sha256'],
                    'attachments':current['attachments']}
        check(receipt == expected, 409, 'revision_conflict')
        for meta, item in zip(current['attachments'],current['attachment_bytes']):
            check(digest(base64.b64decode(item['base64'])) == meta['sha256'], 409, 'attachment_changed')
        with self.connect() as db:
            db.execute("UPDATE feedback SET state=CASE WHEN state='processed' THEN state ELSE 'agent_read' END,ack=? WHERE id=?", (canonical(expected),identity))
        return self.get(identity)

    def result(self, identity, revision, description):
        check(type(description) is str and 0 < len(description) <= 8000)
        check(type(revision) is int and revision == 1, 409, 'revision_conflict')
        result = {'revision':revision,'description':description,'processed_at':int(time.time())}
        with self.connect() as db:
            # connect holds BEGIN IMMEDIATE before the state read, including
            # across independent Owner processes. No SELECT-before-BEGIN race.
            row = db.execute('SELECT ack,result FROM feedback WHERE id=?',(identity,)).fetchone()
            check(row is not None, 404, 'unknown_feedback')
            check(row[0] is not None, 409, 'ack_required')
            old = row[1]
            check(old is None or loads(old)['description'] == description, 409, 'result_conflict')
            if old is None:
                changed = db.execute("UPDATE feedback SET state='processed',result=? WHERE id=? AND result IS NULL",
                                     (canonical(result),identity)).rowcount
                check(changed == 1,409,'result_conflict')
        return self.get(identity)
