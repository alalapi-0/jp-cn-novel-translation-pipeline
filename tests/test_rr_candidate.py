"""Only public synthetic feedback and TemporaryDirectory state. No business imports."""
import base64
import hashlib
import hmac
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from workbench.rr_review.core import Store, Refused, canonical, digest, multipart, loads, ORIGIN
from workbench.rr_review.runtime import Runtime

class Feedback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)/'rr'
        self.store = Store(self.state)
        self.device = 'a'*64
        self.source = dict(commit='1'*40,build_id='2'*64,dirty=True)
        self.resource = dict(id='public-review',sha256='3'*64,mode='readonly',preview_version='v1')
        self.manifest = dict(source=self.source,page_paths=['/review/'],resources=[self.resource])
        self.payload = dict(schema=1,client_request_id=str(uuid.uuid4()),project_id='light-novel',page_path='/review/',source=self.source,resource=self.resource,description='PUBLIC fixture issue',expected='PUBLIC expected',actual='PUBLIC actual',steps='PUBLIC steps',submitted_at='2026-10-22T12:00:00Z',attachments=[dict(attachment_id='attachment_0',size=6,sha256=digest(b'PUBLIC'))])
        self.parts = {'attachment.0':(b'PUBLIC','text/plain')}

    def submit(self):
        return self.store.submit(self.device,self.payload,self.parts,self.manifest)

    def test_restart_idempotency_device_isolation_and_conflict(self):
        status, receipt = self.submit(); self.assertEqual(status,201)
        self.store = Store(self.state)
        again = self.submit(); self.assertEqual(again[0],200); self.assertEqual(again[1],receipt)
        self.assertEqual(self.store.get(self.payload['client_request_id'],self.device,True),receipt)
        with self.assertRaises(Refused): self.store.get(receipt['feedback_id'],'b'*64)
        self.payload['description'] = 'changed PUBLIC'
        with self.assertRaises(Refused) as error: self.submit()
        self.assertEqual(error.exception.status,409)

    def test_atomic_attachment_mismatch_and_version_rejection(self):
        self.parts['attachment.0'] = (b'BAD','text/plain')
        with self.assertRaises(Refused): self.submit()
        self.assertEqual(self.store.pending(),[])
        self.parts = {'attachment.0':(b'PUBLIC','text/plain')}
        self.payload['source'] = {**self.source,'dirty':False}
        with self.assertRaises(Refused): self.submit()
        self.assertEqual(self.store.pending(),[])

    def test_read_ack_result_and_revision_conflict(self):
        _,value = self.submit(); identity=value['feedback_id']
        with self.assertRaises(Refused): self.store.result(identity,1,'done')
        read = self.store.read(identity)
        self.assertEqual(base64.b64decode(read['attachment_bytes'][0]['base64']),b'PUBLIC')
        ack = {k:read[k] for k in ('revision','payload_sha256','attachments')}
        with self.assertRaises(Refused): self.store.ack(identity,{**ack,'revision':2})
        self.assertEqual(self.store.ack(identity,ack)['state'],'agent_read')
        self.assertEqual(self.store.result(identity,1,'PUBLIC processed')['state'],'processed')
        self.assertEqual(self.store.ack(identity,ack)['state'],'processed')
        with self.assertRaises(Refused): self.store.result(identity,1,'overwrite')

    def test_symlink_state_and_duplicate_json_refused(self):
        link=Path(self.tmp.name)/'link';link.symlink_to(self.state)
        with self.assertRaises(Refused): Store(link)
        with self.assertRaises(Refused): loads(b'{"a":1,"a":2}')
        with self.assertRaises(Refused): loads(b'{"a":1.5}')

    def test_real_multipart_parsing_and_unknown_fields(self):
        def part(name,data,mime):
            return b'--PUBLIC\r\nContent-Disposition: form-data; name="'+name.encode()+b'"\r\nContent-Type: '+mime.encode()+b'\r\n\r\n'+data+b'\r\n'
        body=part('feedback',canonical(self.payload),'application/json')+part('attachment.0',b'PUBLIC','text/plain')+b'--PUBLIC--\r\n'
        payload,parts=multipart(body,'multipart/form-data; boundary=PUBLIC')
        self.assertEqual(self.store.submit(self.device,payload,parts,self.manifest)[0],201)
        with self.assertRaises(Refused): multipart(body.replace(b'name="attachment.0"',b'name="unknown"'),'multipart/form-data; boundary=PUBLIC')

class Authentication(unittest.TestCase):
    def test_bound_assertion_replay_expiry_and_origin(self):
        # Explicit synthetic key/provider. No UID996 or native adoption claim.
        runtime = Runtime.__new__(Runtime)
        runtime.current=lambda:{'expires':int(time.time())+60}
        key=b'PUBLIC fixture key only!'+b'x'*16
        def token(challenge, **changes):
            now=int(time.time())
            value=dict(v=1,challenge=challenge,device_sha256='a'*64,project_id='light-novel',origin=ORIGIN,method='GET',path='/__rr/v1/manifest',body_sha256=digest(b''),nonce=str(uuid.uuid4()),issued_at=now,expires=now+25)
            value.update(changes)
            value['mac']=hmac.new(key,canonical(value),hashlib.sha256).hexdigest()
            return base64.urlsafe_b64encode(canonical(value)).decode().rstrip('=')
        runtime.challenges={'c'*64:time.time()+30}
        with patch('workbench.rr_review.runtime.key_from_provider',return_value=key):
            encoded=token('c'*64)
            self.assertEqual(runtime.authorize(encoded,'GET','/__rr/v1/manifest',b'',ORIGIN),'a'*64)
            with self.assertRaises(Refused): runtime.authorize(encoded,'GET','/__rr/v1/manifest',b'',ORIGIN)
            runtime.challenges={'c'*64:time.time()+30}
            for changes in ({'project_id':'other'}, {'expires':int(time.time())-1},{'body_sha256':'f'*64}):
                with self.assertRaises(Refused): runtime.authorize(token('c'*64,**changes),'GET','/__rr/v1/manifest',b'',ORIGIN)
            with self.assertRaises(Refused): runtime.authorize(token('c'*64),'GET','/__rr/v1/manifest',b'','https://wrong.invalid')

    def test_no_registration_means_no_runtime_or_store(self):
        with patch('workbench.rr_review.runtime.protected',side_effect=Refused(503,'registration_unavailable')):
            with self.assertRaises(Refused): Runtime()


class RepairBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def store(self, name='rr'):
        store = Store(self.root/name)
        self.addCleanup(store.close)
        return store

    def test_database_replacement_symlink_hardlink_mode_and_parent(self):
        import shutil
        for variant in ('replace','symlink','hardlink','mode','parent'):
            with self.subTest(variant=variant):
                store = self.store(variant)
                database = store.path
                if variant == 'mode':
                    database.chmod(0o640)
                elif variant == 'hardlink':
                    os.link(database,self.root/'other-link')
                elif variant == 'parent':
                    original = store.directory
                    original.rename(self.root/'moved-parent')
                    original.mkdir(mode=0o700)
                    shutil.copyfile(self.root/'moved-parent/feedback.sqlite3',database)
                else:
                    database.rename(store.directory/'old-db')
                    if variant == 'symlink': database.symlink_to(store.directory/'old-db')
                    else:
                        shutil.copyfile(store.directory/'old-db',database);database.chmod(0o600)
                with self.assertRaises((Refused,OSError)): store.pending()

    def test_sqlite_actual_open_inode_detects_aba_replacement(self):
        import sqlite3
        import shutil
        store = self.store()
        real_connect = sqlite3.connect
        original = store.path
        def replaced(*args,**kwargs):
            held = original.with_name('held')
            original.rename(held)
            shutil.copyfile(held, original);original.chmod(0o600)
            connection = real_connect(*args,**kwargs)
            original.unlink();held.rename(original)
            return connection
        with patch('workbench.rr_review.core.sqlite3.connect',side_effect=replaced):
            with self.assertRaises(Refused): store.pending()
        self.assertEqual(store.pending(),[])

    def test_replacement_during_sql_aborts_operation(self):
        import sqlite3
        store = self.store()
        with self.assertRaises((Refused,sqlite3.DatabaseError)):
            with store.connect() as db:
                store.path.rename(store.path.with_name('held'))
                store.path.symlink_to(store.path.with_name('held'))
                db.execute('SELECT id FROM feedback').fetchall()

    def test_fifo_is_refused_without_blocking(self):
        import subprocess
        fifo = self.root/'fifo';os.mkfifo(fifo)
        script = "from workbench.rr_review.core import plain_file,Refused\nimport sys\ntry: plain_file(sys.argv[1],10)\nexcept Refused: sys.exit(0)\nsys.exit(1)"
        result = subprocess.run([sys.executable,'-c',script,str(fifo)],timeout=2,
                                env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src'), 'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_parent_symlink_and_swap_file_reads(self):
        from workbench.rr_review.core import plain_file
        real = self.root/'real';real.mkdir();(real/'x').write_bytes(b'PUBLIC')
        alias = self.root/'alias';alias.symlink_to(real)
        with self.assertRaises((Refused,OSError)): plain_file(alias/'x',20)
        original_read = os.read
        def changed(fd,size):
            data=original_read(fd,size)
            if data:
                (real/'x').rename(real/'old');(real/'x').write_bytes(b'PUBLIC')
            return data
        with patch('workbench.rr_review.core.os.read',side_effect=changed):
            with self.assertRaises(Refused): plain_file(real/'x',20)

    def test_parallel_owner_results_conflict_and_same_value_is_idempotent(self):
        import concurrent.futures
        import threading
        store = self.store()
        with store.connect() as db:
            db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?,?)',('rrfb_public','a'*64,str(uuid.uuid4()),canonical({'attachments':[]}),digest(b'PUBLIC'),0,'agent_read',canonical({'revision':1}),None))
        other = Store(store.directory);self.addCleanup(other.close)
        barrier = threading.Barrier(2)
        def run(pair):
            owner,description = pair
            barrier.wait(timeout=2)
            try:
                return owner.result('rrfb_public',1,description)['result']['description']
            except Refused as error:
                return error.code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            values=list(pool.map(run,[(store,'PUBLIC one'),(other,'PUBLIC two')]))
        self.assertEqual(values.count('result_conflict'),1,values)
        winner = store.get('rrfb_public')['result']['description']
        self.assertIn(winner,values)
        self.assertEqual(other.result('rrfb_public',1,winner)['result']['description'],winner)

class BuildRepair(unittest.TestCase):
    def setUp(self):
        import importlib
        self.builder=importlib.import_module('workbench.rr_review.build')
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for name in self.builder.INPUTS:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(('PUBLIC '+name).encode())
        self.destination=self.root/'deploy/rr/build'
        self.root_patch=patch.object(self.builder,'ROOT',self.root);self.root_patch.start();self.addCleanup(self.root_patch.stop)
        self.build_patch=patch.object(self.builder,'BUILD',self.destination);self.build_patch.start();self.addCleanup(self.build_patch.stop)
        self.git_calls=[]
        def git(args,**kwargs):
            self.git_calls.append((args,kwargs.get('timeout')))
            return b'1'*40+b'\n' if args[1]=='rev-parse' else b'?? PUBLIC\n'
        self.git_patch=patch.object(self.builder.subprocess,'check_output',side_effect=git);self.git_patch.start();self.addCleanup(self.git_patch.stop)

    def build(self,artifacts=()):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            return self.builder.build(artifacts)

    def test_explicit_inputs_resource_bytes_and_finite_git_timeouts(self):
        unknown=self.root/'src/workbench/rr_review/future_private.py';unknown.write_bytes(b'PUBLIC must not enter')
        receipt=self.build()
        inventory=loads((self.destination/'inventory.json').read_bytes())['inputs']
        self.assertEqual(set(inventory),set(self.builder.INPUTS))
        self.assertNotIn(unknown.relative_to(self.root).as_posix(),inventory)
        manifest=loads((self.destination/'manifest.json').read_bytes())
        for resource in manifest['resources']:
            self.assertEqual(digest((self.destination/resource['id']).read_bytes()),resource['sha256'])
        self.assertTrue(all(timeout is not None and 0<timeout<=3 for _,timeout in self.git_calls))
        self.assertEqual(receipt['source']['build_id'],digest(canonical(inventory)))

    def test_approved_artifact_and_build_ancestor_symlinks_rejected(self):
        real=self.root/'public';real.mkdir();(real/'x.txt').write_bytes(b'PUBLIC')
        local=self.root/'.local';local.mkdir();(local/'rr-approved').symlink_to(real)
        with self.assertRaises((Refused,OSError)): self.build([str(local/'rr-approved/x.txt')])
        self.assertFalse(self.destination.exists())
        rr=self.root/'deploy/rr';rr.rename(self.root/'moved-rr');rr.symlink_to(self.root/'moved-rr')
        with self.assertRaises((Refused,OSError)): self.build()
        self.assertFalse(self.destination.exists())

    def test_single_capture_survives_change_and_restore_without_mixed_resource(self):
        original=self.builder.plain_file
        target=self.root/'src/workbench/rr_review/review.html'
        initial=target.read_bytes();calls=0
        def reading(path,limit):
            nonlocal calls
            if Path(path)==target:
                calls+=1
                if calls==2:
                    # Restore before final verification. A builder that rereads
                    # resources separately would capture this temporary value.
                    target.write_bytes(initial)
                raw=original(path,limit)
                if calls==1: target.write_bytes(b'PUBLIC transient changed page')
                return raw
            return original(path,limit)
        with patch.object(self.builder,'plain_file',side_effect=reading): self.build()
        self.assertEqual((self.destination/'review-page').read_bytes(),initial)
        inventory=loads((self.destination/'inventory.json').read_bytes())['inputs']
        self.assertEqual(inventory['src/workbench/rr_review/review.html'],digest(initial))

    def test_changed_snapshot_and_git_timeout_leave_no_complete_manifest(self):
        import subprocess
        original=self.builder.plain_file
        target=self.root/'src/workbench/rr_review/review.html';changed=False
        def reading(path,limit):
            nonlocal changed
            raw=original(path,limit)
            if Path(path)==target and not changed:
                changed=True;target.write_bytes(b'PUBLIC changed')
            return raw
        with patch.object(self.builder,'plain_file',side_effect=reading):
            with self.assertRaises(Refused): self.build()
        self.assertFalse((self.destination/'manifest.json').exists())
        with patch.object(self.builder.subprocess,'check_output',side_effect=subprocess.TimeoutExpired('git',0.1)):
            with self.assertRaises(subprocess.TimeoutExpired): self.build()
        self.assertFalse((self.destination/'manifest.json').exists())

    def test_total_wall_clock_deadline_interrupts_blocking_git(self):
        def slow(*_,**__): time.sleep(2);return b''
        start=time.monotonic()
        with patch.object(self.builder,'MAX_SECONDS',0.05),patch.object(self.builder.subprocess,'check_output',side_effect=slow):
            with self.assertRaises(Refused) as error: self.build()
        self.assertEqual(error.exception.code,'build_deadline')
        self.assertLess(time.monotonic()-start,1)
        self.assertFalse(self.destination.exists())

class OwnerProcesses(unittest.TestCase):
    def test_two_owner_processes_cannot_overwrite_result(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            store=Store(root/'state')
            try:
                with store.connect() as db:
                    db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?,?)',('rrfb_public','a'*64,str(uuid.uuid4()),canonical({'attachments':[]}),digest(b'PUBLIC'),0,'agent_read',canonical({'revision':1}),None))
                code = """import sys,time
from pathlib import Path
from workbench.rr_review.core import Store,Refused
p=Path(sys.argv[1]); s=Store(p/'state'); name=sys.argv[2]
try:
 (p/(name+'.ready')).touch()
 until=time.monotonic()+3
 while not (p/'start').exists():
  if time.monotonic()>until: raise RuntimeError('fixture barrier timeout')
  time.sleep(.005)
 try: print(s.result('rrfb_public',1,name)['result']['description'])
 except Refused as error: print(error.code)
finally: s.close()
"""
                children=[]
                try:
                    env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src'),'PYTHONDONTWRITEBYTECODE':'1'}
                    for name in ('PUBLIC_one','PUBLIC_two'):
                        children.append(subprocess.Popen([sys.executable,'-c',code,str(root),name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env))
                    until=time.monotonic()+3
                    while not all((root/(name+'.ready')).exists() for name in ('PUBLIC_one','PUBLIC_two')):
                        self.assertLess(time.monotonic(),until,'fixture startup timeout')
                        time.sleep(.005)
                    (root/'start').touch()
                    results=[]
                    for child in children:
                        stdout,stderr=child.communicate(timeout=4)
                        self.assertEqual(child.returncode,0,stderr)
                        results.append(stdout.strip())
                    self.assertEqual(results.count('result_conflict'),1,results)
                    self.assertIn(store.get('rrfb_public')['result']['description'],results)
                finally:
                    for child in children:
                        if child.poll() is None: child.kill()
                        child.communicate(timeout=2)
            finally: store.close()


class NativeCompatibility(unittest.TestCase):
    """Public documents/Owner-root fixtures only; no native service, sockets or keys."""
    def setUp(self):
        import importlib
        import copy
        from workbench.rr_review.core import identity
        self.module=importlib.import_module('workbench.rr_review.runtime')
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.build=self.root/'build';self.build.mkdir()
        self.input=self.root/'public.txt';self.input.write_bytes(b'PUBLIC engineering input')
        self.runtime=Runtime.__new__(Runtime)
        self.runtime.root_identity=identity(self.root.lstat())
        self.runtime.inventory={'inputs':{'public.txt':digest(self.input.read_bytes())}}
        self.runtime.inventory_bytes=canonical(self.runtime.inventory)
        self.runtime.manifest={'source':{'commit':'1'*40,'build_id':digest(canonical(self.runtime.inventory['inputs'])),'dirty':True}}
        self.runtime.manifest_bytes=canonical(self.runtime.manifest)
        (self.build/'manifest.json').write_bytes(self.runtime.manifest_bytes)
        (self.build/'inventory.json').write_bytes(self.runtime.inventory_bytes)
        self.profile={'schema':2,'task_id':'remote-project-review-v1','uid':996,'gid':984,
                      'origin':'https://rr-personal-control-hub.invalid:9419',
                      'valid_from_unix':100,'expires_at_unix':200,
                      'projects':{'light-novel':{'origin':ORIGIN,'valid_from_unix':120}}}
        self.policy={'schema':1,'projects':{'light-novel':{'asset_dir':None,'backend':None,'kind':'ssr','origin':ORIGIN,'root':str(self.root),'routes':[]}}}
        def document(path):
            return copy.deepcopy(self.profile if path==self.module.PROFILE else self.policy)
        # Only native document loading and protected metadata are fixture doubles.
        # Source bytes are real temp files and real plain_file checks.
        for target,value in [('ROOT',self.root),('BUILD',self.build)]:
            patcher=patch.object(self.module,target,value);patcher.start();self.addCleanup(patcher.stop)
        self.protected=patch.object(self.module,'protected',side_effect=lambda path,*_,**__:Path(path).lstat()).start()
        self.addCleanup(patch.stopall)
        patch.object(self.module,'public_document',side_effect=document).start()
        patch.object(self.module.time,'time',return_value=150).start()
        patch.object(self.module.subprocess,'check_output',return_value=b'1'*40+b'\n').start()

    def test_registered_pair_and_current_rereads_without_receipt(self):
        self.assertEqual(self.runtime.current(),{'expires':200,'valid_from':120})
        self.profile['projects'].clear()
        with self.assertRaises(Refused): self.runtime.current()

    def test_global_and_project_expiry_future_and_type_rejected(self):
        import copy
        baseline=copy.deepcopy(self.profile)
        for key,value in [('expires_at_unix',150),('valid_from_unix',151),('schema',True),('uid',1000),('gid',1000),('task_id','other'),('origin',ORIGIN)]:
            with self.subTest(key=key):
                self.profile=copy.deepcopy(baseline);self.profile[key]=value
                with self.assertRaises(Refused): self.runtime.current()
        for start in (151,True):
            self.profile=copy.deepcopy(baseline);self.profile['projects']['light-novel']['valid_from_unix']=start
            with self.assertRaises(Refused): self.runtime.current()
        self.profile=copy.deepcopy(baseline);self.profile['projects']['light-novel']['origin']='https://wrong.invalid'
        with self.assertRaises(Refused): self.runtime.current()

    def test_missing_or_wrong_policy_root_kind_origin_and_fields(self):
        import copy
        baseline=copy.deepcopy(self.policy)
        for key,value in [('root','/other'),('kind','static'),('origin','https://wrong.invalid'),('routes',['/api']),('backend',8080),('asset_dir','workspace')]:
            with self.subTest(key=key):
                self.policy=copy.deepcopy(baseline);self.policy['projects']['light-novel'][key]=value
                with self.assertRaises(Refused): self.runtime.current()
        self.policy=copy.deepcopy(baseline);self.policy['projects'].clear()
        with self.assertRaises(Refused): self.runtime.current()
        self.policy=copy.deepcopy(baseline);self.policy['schema']=2
        with self.assertRaises(Refused): self.runtime.current()

    def test_captured_root_identity_manifest_inventory_source_and_head_rejected(self):
        original=self.runtime.root_identity
        self.runtime.root_identity=(0,0,*original[2:])
        with self.assertRaises(Refused): self.runtime.current()
        self.runtime.root_identity=original
        for name in ('manifest.json','inventory.json'):
            path=self.build/name;before=path.read_bytes();path.write_bytes(b'{}')
            with self.assertRaises(Refused): self.runtime.current()
            path.write_bytes(before)
        self.input.write_bytes(b'PUBLIC changed')
        with self.assertRaises(Refused): self.runtime.current()
        self.input.write_bytes(b'PUBLIC engineering input')
        with patch.object(self.module.subprocess,'check_output',return_value=b'2'*40+b'\n'):
            with self.assertRaises(Refused): self.runtime.current()

    def test_document_pair_update_and_expiry_during_current_rejected(self):
        import copy
        profile=copy.deepcopy(self.profile);policy=copy.deepcopy(self.policy)
        changed=copy.deepcopy(profile);changed['expires_at_unix']=201
        with patch.object(self.module,'public_document',side_effect=[profile,policy,changed,policy]):
            with self.assertRaises(Refused): self.runtime.current()
        with patch.object(self.module.time,'time',side_effect=[150,200]):
            with self.assertRaises(Refused): self.runtime.current()

    def test_unit_namespace_absence_and_required_resource_directives(self):
        unit=(Path(__file__).resolve().parents[1]/'deploy/rr/light-novel-rr.service').read_text()
        directives=dict(line.split('=',1) for line in unit.splitlines() if '=' in line and not line.startswith('#'))
        for name in ('PrivateTmp','ProtectSystem','ProtectHome','ReadWritePaths'):
            self.assertNotIn(name,directives)
        for name,value in {'RestrictAddressFamilies':'AF_UNIX','NoNewPrivileges':'yes','MemoryMax':'96M','MemorySwapMax':'0','CPUQuota':'20%','TasksMax':'8','LimitCORE':'0','Restart':'on-failure','RestartSec':'15s','StartLimitIntervalSec':'300','StartLimitBurst':'3'}.items():
            self.assertEqual(directives[name],value)

class NativeDocumentMetadata(unittest.TestCase):
    def test_root0444_regular_single_link_and_protected_ancestors_required(self):
        import importlib
        import stat
        from types import SimpleNamespace
        module=importlib.import_module('workbench.rr_review.runtime')
        target=Path('/PUBLIC/native/profile.json')
        base=dict(st_mode=stat.S_IFREG|0o444,st_uid=0,st_gid=0,st_nlink=1,st_dev=1,st_ino=10,st_size=2,st_mtime_ns=1,st_ctime_ns=1)
        mutations=({}, {'st_uid':65534}, {'st_mode':stat.S_IFREG|0o644}, {'st_nlink':2}, {'st_mode':stat.S_IFIFO|0o444})
        for changes in mutations:
            def info(path):
                if path==target: return SimpleNamespace(**{**base,**changes})
                return SimpleNamespace(**{**base,'st_mode':stat.S_IFDIR|0o755})
            with self.subTest(changes=changes),patch.object(Path,'lstat',side_effect=None,autospec=True) as mocked:
                mocked.side_effect=info
                if not changes: self.assertEqual(module.protected(target,0,0o444).st_uid,0)
                else:
                    with self.assertRaises(Refused): module.protected(target,0,0o444)
        for mode in (stat.S_IFLNK|0o777,stat.S_IFDIR|0o775):
            def info(path): return SimpleNamespace(**{**base,'st_mode':mode if str(path)=='/PUBLIC/native' else (base['st_mode'] if path==target else stat.S_IFDIR|0o755)})
            with patch.object(Path,'lstat',autospec=True,side_effect=info):
                with self.assertRaises(Refused): module.protected(target,0,0o444)

if __name__ == '__main__': unittest.main()
