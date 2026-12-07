"""Fail-closed Unix HTTP runtime; no TCP, production API or anonymous mode."""
import array
import base64
import fcntl
import hmac
import os
from pathlib import Path
import secrets
import signal
import socket
import socketserver
import stat
import struct
import subprocess
import time
from http.server import BaseHTTPRequestHandler
from .core import PROJECT, ORIGIN, SOCKET, MAX_BODY, HEX, Refused, check, canonical, digest, loads, multipart, plain_file, safe_path, uuid_ok, Store, identity, Directory

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / 'deploy/rr/build'
PROFILE = Path('/var/lib/remote-project-review-v1/profile.json')
POLICY = Path('/usr/local/lib/remote-project-review-v1/config/projects.json')
PROFILE_ORIGIN = 'https://rr-personal-control-hub.invalid:9419'
PROVIDER = '/run/rr-project-keys/key.sock'
OWNER, GATEWAY, GROUP = 1000, 996, 984

def protected(path, uid, mode=None, directory=False):
    path = Path(path)
    for parent in reversed((path, *path.parents)):
        info = parent.lstat()
        check(not stat.S_ISLNK(info.st_mode) and not info.st_mode & 0o022, 503, 'unsafe_path')
    info = path.lstat()
    check(info.st_uid == uid and (mode is None or stat.S_IMODE(info.st_mode) == mode)
          and (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
          and (directory or info.st_nlink == 1), 503, 'unsafe_path')
    return info

def public_document(path):
    # Root0444, regular single-link, protected ancestor chain, stable identity.
    before = protected(path, 0, 0o444)
    raw = plain_file(path, 131072)
    after = protected(path, 0, 0o444)
    check(identity(before) == identity(after)
          and (before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
              (after.st_size, after.st_mtime_ns, after.st_ctime_ns),
          503, 'native_document_changed')
    return loads(raw)

def key_from_provider():
    # Key material only enters project RAM via the actual gateway's sealed readonly FD.
    parent = Path(PROVIDER).parent.lstat()
    node = Path(PROVIDER).lstat()
    check(stat.S_ISDIR(parent.st_mode) and parent.st_uid == GATEWAY and parent.st_gid == GROUP
          and stat.S_IMODE(parent.st_mode) == 0o750 and stat.S_ISSOCK(node.st_mode)
          and node.st_uid == GATEWAY and node.st_gid == GROUP and stat.S_IMODE(node.st_mode) == 0o660,
          503, 'provider_unavailable')
    received = []
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
            client.settimeout(3)
            client.connect(PROVIDER)
            _,uid,gid = struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            check((uid,gid) == (GATEWAY,GROUP), 503, 'provider_peer_refused')
            client.sendall(canonical({'schema':1,'project_id':PROJECT,'recipient_uid':OWNER})+b'\n')
            data,anc,flags,_ = client.recvmsg(513,socket.CMSG_SPACE(64),socket.MSG_CMSG_CLOEXEC)
            for level,kind,raw in anc:
                check(level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS, 503, 'provider_packet_invalid')
                values = array.array('i'); values.frombytes(raw[:len(raw)-len(raw)%values.itemsize])
                received.extend(values)
            check(not flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC) and len(received) == 1
                  and data == canonical({'schema':1,'project_id':PROJECT,'key_fd':True})+b'\n',503,'provider_packet_invalid')
            fd = received[0]
            info = os.fstat(fd)
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 0 and 32 <= info.st_size <= 64
                  and fcntl.fcntl(fd,fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
                  and fcntl.fcntl(fd,fcntl.F_GETFD) & fcntl.FD_CLOEXEC
                  and fcntl.fcntl(fd,fcntl.F_GET_SEALS) & seals == seals,503,'provider_fd_invalid')
            value = os.pread(fd,65,0)
            check(len(value) == info.st_size,503,'provider_fd_invalid')
            return value
    finally:
        for fd in received:
            os.close(fd)

class Runtime:
    def __init__(self):
        self.root_identity = identity(protected(ROOT, OWNER, directory=True))
        self.manifest_bytes = plain_file(BUILD/'manifest.json',131072)
        self.manifest = loads(self.manifest_bytes)
        self.inventory_bytes = plain_file(BUILD/'inventory.json',131072)
        self.inventory = loads(self.inventory_bytes)
        check(digest(canonical(self.inventory['inputs'])) == self.manifest['source']['build_id'],503,'inventory_changed')
        self.challenges = {}
        self.current()
        self.store = Store(ROOT/'.local/rr-light-novel')

    def current(self):
        # Existing native public documents are the sole registration authority.
        # No project-invented Root receipt or administrator step is required.
        check(identity(protected(ROOT, OWNER, directory=True)) == self.root_identity,
              503, 'project_root_changed')
        profile, policy = public_document(PROFILE), public_document(POLICY)
        now = time.time()
        check(type(profile) is dict and set(profile) == {
                  'schema','task_id','uid','gid','origin','projects',
                  'valid_from_unix','expires_at_unix'}
              and type(profile['schema']) is int and profile['schema'] == 2
              and profile['task_id'] == 'remote-project-review-v1'
              and type(profile['uid']) is int and profile['uid'] == GATEWAY
              and type(profile['gid']) is int and profile['gid'] == GROUP
              and profile['origin'] == PROFILE_ORIGIN
              and type(profile['projects']) is dict
              and type(profile['valid_from_unix']) is int
              and type(profile['expires_at_unix']) is int
              and profile['valid_from_unix'] <= now < profile['expires_at_unix'],
              503, 'native_profile_unavailable')
        project = profile['projects'].get(PROJECT)
        check(type(project) is dict and set(project) == {'origin','valid_from_unix'}
              and project['origin'] == ORIGIN and type(project['valid_from_unix']) is int
              and project['valid_from_unix'] <= now < profile['expires_at_unix'],
              503, 'native_project_unavailable')
        check(type(policy) is dict and set(policy) == {'schema','projects'}
              and type(policy['schema']) is int and policy['schema'] == 1
              and type(policy['projects']) is dict, 503, 'native_policy_unavailable')
        expected = {'asset_dir':None, 'backend':None, 'kind':'ssr', 'origin':ORIGIN,
                    'root':str(ROOT), 'routes':[]}
        check(policy['projects'].get(PROJECT) == expected, 503, 'native_policy_unavailable')
        check(plain_file(BUILD/'manifest.json',131072) == self.manifest_bytes
              and plain_file(BUILD/'inventory.json',131072) == self.inventory_bytes,
              409, 'build_changed')
        check(subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,timeout=3).decode().strip() == self.manifest['source']['commit'],409,'source_changed')
        for name, sha in self.inventory['inputs'].items():
            check(safe_path('/'+name) and digest(plain_file(ROOT/name,262144)) == sha,409,'source_changed')
        # Repeat root and public-document checks after source validation. An update
        # during the read fails closed; the next request may read the new pair.
        check(identity(protected(ROOT, OWNER, directory=True)) == self.root_identity,
              503, 'project_root_changed')
        check(public_document(PROFILE) == profile and public_document(POLICY) == policy,
              503, 'native_registration_changed')
        check(max(profile['valid_from_unix'], project['valid_from_unix']) <= time.time() <
              profile['expires_at_unix'], 503, 'native_profile_unavailable')
        return {'expires':profile['expires_at_unix'],
                'valid_from':max(profile['valid_from_unix'], project['valid_from_unix'])}

    def challenge(self):
        self.current()
        key_from_provider()  # Native provider revalidates its lease; no cached-key fallback.
        now = time.time()
        self.challenges = {k:v for k,v in self.challenges.items() if v > now}
        check(len(self.challenges) < 128,503,'busy')
        token = secrets.token_hex(32)
        self.challenges[token] = now + 30
        return {'challenge':token}

    def authorize(self, encoded, method, path, body, origin):
        receipt = self.current()
        check(origin == ORIGIN,403,'wrong_origin')
        try:
            check(type(encoded) is str and len(encoded) <= 4096)
            envelope = loads(base64.b64decode(encoded+'='*((-len(encoded))%4),altchars=b'-_',validate=True))
            check(set(envelope) == {'v','challenge','device_sha256','project_id','origin','method','path','body_sha256','nonce','issued_at','expires','mac'})
            mac = envelope.pop('mac')
            check(type(mac) is str and HEX.fullmatch(mac))
            check(hmac.compare_digest(hmac.new(key_from_provider(),canonical(envelope),'sha256').hexdigest(),mac),403,'authentication_refused')
            now = time.time()
            check(type(envelope['issued_at']) is int and type(envelope['expires']) is int
                  and now-30 <= envelope['issued_at'] <= now
                  and now < envelope['expires'] <= min(envelope['issued_at']+30,receipt['expires'])
                  and type(envelope['v']) is int and envelope['v'] == 1
                  and envelope['project_id'] == PROJECT and envelope['origin'] == ORIGIN
                  and envelope['method'] == method and envelope['path'] == path
                  and envelope['body_sha256'] == digest(body) and uuid_ok(envelope['nonce'])
                  and type(envelope['device_sha256']) is str and HEX.fullmatch(envelope['device_sha256']),403,'authentication_refused')
            expires = self.challenges.pop(envelope['challenge'],0)
            check(expires > now,403,'replay_refused')
            return envelope['device_sha256']
        except (ValueError, TypeError, KeyError):
            raise Refused(403,'authentication_refused') from None

    def dispatch(self, method, path, body, mime, device):
        if method == 'GET' and path == '/__rr/v1/manifest':
            return 200, self.manifest_bytes, 'application/json'
        for group in ('pages','resources'):
            for route in self.manifest['routes'][group]:
                if method == route['method'] and path == route['path']:
                    asset = next(r for r in self.manifest['resources'] if r['id'] == route['resource_id'])
                    data = plain_file(BUILD/asset['id'],262144)
                    check(digest(data) == asset['sha256'] and len(data) == asset['size'],409,'resource_changed')
                    return 200,data,asset['content_type']
        if method == 'GET':
            from .reader import HISTORY, history_key, stable
            key = history_key(path)
            if path == '/api/novel/review' or path == HISTORY or key is not None:
                selection = '' if path == HISTORY else key
                return 200,canonical(stable(ROOT, selection)),'application/json'
        prefix = '/__rr/v1/feedback'
        if method == 'POST' and path == prefix:
            payload,parts = multipart(body,mime)
            from .reader import verify_target
            verify_target(ROOT, self.store, device, payload, Refused)
            status,value = self.store.submit(device,payload,parts,self.manifest)
            return status,canonical(value),'application/json'
        if method == 'GET' and path.startswith(prefix+'/'):
            tail = path[len(prefix)+1:].split('/')
            if len(tail) == 2 and tail[0] == 'by-request' and uuid_ok(tail[1]):
                value = self.store.get(tail[1],device,True)
            elif len(tail) == 1:
                value = self.store.get(tail[0],device)
            elif len(tail) == 3 and tail[1] == 'attachments':
                data,mime = self.store.attachment(tail[0],tail[2],device)
                return 200,data,mime
            else:
                raise Refused(404,'unknown_route')
            return 200,canonical(value),'application/json'
        raise Refused(404,'unknown_route')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        try:
            self.connection.settimeout(5)
            _,uid,gid = struct.unpack('3i',self.connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            check((uid,gid) == (GATEWAY,GROUP),403,'gateway_peer_refused')
            check(len(self.headers.as_bytes()) <= 16384 and all(len(self.headers.get_all(name)) == 1 for name in self.headers),400)
            check(self.headers.get('Host') == 'pch-rr.local',403,'wrong_host')
            from .reader import history_key
            allowed = (self.command == 'GET' and history_key(self.path) is not None) if '?' in self.path else safe_path(self.path)
            check(allowed and self.headers.get('Transfer-Encoding') is None)
            length = self.headers.get('Content-Length','0')
            check(length.isascii() and length.isdigit() and len(length) <= 8)
            length = int(length)
            check(length <= MAX_BODY,413,'feedback_limit')
            check(self.command == 'POST' or length == 0)
            body = self.rfile.read(length)
            check(len(body) == length)
            runtime = self.server.runtime
            if self.command == 'GET' and self.path == '/__rr-local/v1/challenge':
                status,data,mime = 200,canonical(runtime.challenge()),'application/json'
            else:
                device = runtime.authorize(self.headers.get('X-PCH-RR-Auth'),self.command,self.path,body,self.headers.get('Origin'))
                status,data,mime = runtime.dispatch(self.command,self.path,body,self.headers.get('Content-Type'),device)
                runtime.current()  # Lease/source still valid before releasing response.
        except Refused as error:
            status,data,mime = error.status,canonical({'error':error.code}),'application/json'
        except Exception:
            status,data,mime = 503,b'{"error":"project_unavailable"}','application/json'
        self.send_response(status)
        if status == 200 and self.path.partition('?')[0] in ('/api/novel/review','/api/novel/history'):
            self.send_header('X-RR-Data-Build',runtime.manifest['source']['build_id'])
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Connection','close')
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

class Server(socketserver.UnixStreamServer):
    allow_reuse_address = False

def serve():
    check(os.getuid() == OWNER,503,'owner_required')
    parent = Path(SOCKET).parent
    name = Path(SOCKET).name
    st = protected(parent,OWNER,directory=True)
    check(st.st_gid == GROUP and stat.S_IMODE(st.st_mode) == 0o2750,503,'socket_directory_invalid')
    check(not os.path.lexists(SOCKET),503,'socket_exists')
    stopping = False
    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True  # Never raise between bind and ownership capture.
    with Directory(parent) as directory:
        previous = signal.signal(signal.SIGTERM, request_stop)
        server, owned_fd = None, -1
        try:
            runtime = Runtime()
            if stopping:
                return
            # Assign the unbound object before any bind/activate effect. The
            # handler and finally already cover every subsequent startup step.
            server = Server(SOCKET,Handler,bind_and_activate=False)
            server.server_bind()
            owned_fd = os.open(name,os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                               dir_fd=directory.fd)
            owned = os.fstat(owned_fd)
            check(stat.S_ISSOCK(owned.st_mode) and owned.st_uid == OWNER
                  and owned.st_gid == GROUP,503,'socket_identity_invalid')
            # Keep this inode pinned until cleanup, preventing inode reuse. A
            # replaced path must never redirect chmod or authorize its removal.
            if not stopping:
                os.chmod(f'/proc/self/fd/{owned_fd}',0o660)
                info = os.fstat(owned_fd)
                named = os.stat(name,dir_fd=directory.fd,follow_symlinks=False)
                check(info.st_uid == OWNER and info.st_gid == GROUP
                      and stat.S_IMODE(info.st_mode) == 0o660
                      and (named.st_dev,named.st_ino) == (owned.st_dev,owned.st_ino)
                      and stat.S_ISSOCK(named.st_mode),503,'socket_identity_invalid')
                directory.validate()
                server.runtime = runtime
                server.timeout = 0.5
                server.server_activate()
                # shutdown() from the serving thread would deadlock. A signal
                # only sets intent; idle handle_request returns within timeout.
                while not stopping:
                    server.handle_request()
        finally:
            try:
                if server is not None:
                    server.server_close()
            finally:
                try:
                    if owned_fd >= 0:
                        pinned = os.fstat(owned_fd)
                        try:
                            named = os.stat(name,dir_fd=directory.fd,follow_symlinks=False)
                        except FileNotFoundError:
                            pass
                        else:
                            if (stat.S_ISSOCK(named.st_mode)
                                    and (named.st_dev,named.st_ino) == (pinned.st_dev,pinned.st_ino)):
                                directory.validate()
                                try:
                                    os.unlink(name,dir_fd=directory.fd)
                                except FileNotFoundError:
                                    pass
                finally:
                    try:
                        if owned_fd >= 0:
                            os.close(owned_fd)
                    finally:
                        signal.signal(signal.SIGTERM, previous)

if __name__ == '__main__':
    serve()
