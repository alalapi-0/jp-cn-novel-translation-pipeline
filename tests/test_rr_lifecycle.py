"""Real child signals/AF_UNIX only; native registration, keys and DB are fakes."""
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHILD = r'''
import os
from pathlib import Path
import signal
import sys
sys.path.insert(0,sys.argv[1]+'/src')
from workbench.rr_review import runtime
socket_path=Path(sys.argv[2]);phase=sys.argv[3]
# Public isolated transport fixture, not native UID996/Root/provider adoption.
runtime.SOCKET=str(socket_path)
runtime.OWNER=os.getuid()
runtime.GROUP=os.getgid()
def fixture_directory(path,*args,**kwargs):
    assert Path(path)==socket_path.parent
    return Path(path).lstat()
runtime.protected=fixture_directory
class PublicRuntime:
    def __init__(self):
        pass # Never calls real profile/provider/Store or any application API.
runtime.Runtime=PublicRuntime
OriginalServer=runtime.Server
class ReadyServer(OriginalServer):
    def server_bind(self):
        super().server_bind()
        if phase=='after_bind':
            # Synchronously exercise the real gap before serve captures its
            # filesystem identity; the real SIGTERM handler must not abort it.
            os.kill(os.getpid(),signal.SIGTERM)
            os.kill(os.getpid(),signal.SIGTERM)
    def handle_request(self):
        if not getattr(self,'fixture_ready',False):
            self.fixture_ready=True
            print('PUBLIC_FIXTURE_READY',flush=True)
        return super().handle_request()
runtime.Server=ReadyServer
previous=signal.getsignal(signal.SIGTERM)
if phase=='after_bind':
    def caller_handler(_signum,_frame):
        raise AssertionError('caller handler invoked before serve restored it')
    signal.signal(signal.SIGTERM,caller_handler)
    previous=caller_handler
runtime.serve()
assert signal.getsignal(signal.SIGTERM) is previous
print('PUBLIC_HANDLER_RESTORED',flush=True)
'''

class Lifecycle(unittest.TestCase):
    def run_fixture(self,phase):
        with tempfile.TemporaryDirectory(prefix='ln-rr-life-') as temporary:
            directory=Path(temporary)
            directory.chmod(0o2750)
            socket_path=directory/'browser.sock'
            if phase=='existing':
                socket_path.write_bytes(b'PUBLIC existing unknown node')
            child=subprocess.Popen([sys.executable,'-I','-B','-c',CHILD,str(ROOT),str(socket_path),phase],
                                   stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                if phase in ('after_bind','existing'):
                    start=time.monotonic()
                    stdout,stderr=child.communicate(timeout=3)
                    if 'PermissionError' in stderr and 'Operation not permitted' in stderr:
                        self.fail('af_unix_permission_denied: no signal/cleanup acceptance')
                    if phase=='existing':
                        self.assertNotEqual(child.returncode,0)
                        self.assertEqual(socket_path.read_bytes(),b'PUBLIC existing unknown node')
                    else:
                        self.assertEqual(child.returncode,0,stderr)
                        self.assertFalse(os.path.lexists(socket_path))
                        self.assertIn('PUBLIC_HANDLER_RESTORED',stdout)
                    self.assertLess(time.monotonic()-start,3)
                    return
                with selectors.DefaultSelector() as selector:
                    selector.register(child.stdout,selectors.EVENT_READ)
                    ready=selector.select(timeout=3)
                if not ready or child.stdout.readline().strip()!='PUBLIC_FIXTURE_READY':
                    if child.poll() is None:
                        child.terminate()
                    stdout,stderr=child.communicate(timeout=2)
                    category='af_unix_permission_denied' if 'PermissionError' in stderr and 'Operation not permitted' in stderr else 'fixture_startup_failed'
                    self.fail(json.dumps({'phase':'startup','category':category,'child_exit':child.returncode,'socket_exists':socket_path.exists()}))
                before=socket_path.lstat()
                held=directory/'original-node'
                if phase=='replacement':
                    # Keep the original inode alive; never rely on inode reuse.
                    socket_path.rename(held)
                    socket_path.write_bytes(b'PUBLIC replacement must remain')
                elif phase=='deleted':
                    socket_path.unlink()
                start=time.monotonic()
                child.send_signal(signal.SIGTERM)
                if phase=='repeated':
                    time.sleep(0.01)
                    child.send_signal(signal.SIGTERM)
                stdout,stderr=child.communicate(timeout=2)
                elapsed=time.monotonic()-start
                evidence={'phase':phase,'child_exit':child.returncode,'socket_exists':os.path.lexists(socket_path),
                          'elapsed_seconds':round(elapsed,4),'socket_inode':before.st_ino,'socket_device':before.st_dev,'fixture_native_registration':False}
                print(json.dumps(evidence,sort_keys=True))
                self.assertEqual(child.returncode,0,stderr or json.dumps(evidence))
                self.assertIn('PUBLIC_HANDLER_RESTORED',stdout)
                if phase=='replacement':
                    self.assertEqual(socket_path.read_bytes(),b'PUBLIC replacement must remain')
                    self.assertEqual(held.lstat().st_ino,before.st_ino)
                else:
                    self.assertFalse(os.path.lexists(socket_path),json.dumps(evidence))
                self.assertLess(elapsed,2)
            finally:
                if child.poll() is None:
                    child.kill()
                child.communicate(timeout=2)

    def test_sigterm_exits_bounded_and_removes_own_socket(self):
        self.run_fixture('normal')

    def test_replaced_path_and_renamed_original_are_preserved(self):
        self.run_fixture('replacement')

    def test_previously_deleted_path_is_harmless(self):
        self.run_fixture('deleted')

    def test_repeated_sigterm_exits_without_deadlock(self):
        self.run_fixture('repeated')

    def test_sigterm_after_bind_before_capture_cleans_and_restores_caller(self):
        self.run_fixture('after_bind')

    def test_existing_unknown_binding_is_rejected_and_preserved(self):
        self.run_fixture('existing')

if __name__=='__main__': unittest.main()
