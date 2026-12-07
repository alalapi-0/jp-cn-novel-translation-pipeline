"""Real isolated headless browser; HTTP identity is explicitly a public fixture."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import socketserver
import time
from types import SimpleNamespace
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from workbench.rr_review.core import canonical, loads, Store, Refused, digest
from workbench.rr_review.runtime import Runtime

class Browser(unittest.TestCase):
    def test_public_fixture_browser(self):
        with tempfile.TemporaryDirectory() as temporary:
            # Build only a public fixture; never depend on a live adopted bundle.
            build=Path(temporary)/'public-build';build.mkdir(mode=0o700)
            root=Path(__file__).resolve().parents[1]
            assets=[('review-page','src/workbench/rr_review/review.html','text/html; charset=utf-8','pages','/__rr/light-novel/'),
                    ('review-js','src/workbench/rr_review/review.js','text/javascript; charset=utf-8','resources','/__rr/light-novel/review.js'),
                    ('review-css','src/workbench/rr_review/review.css','text/css; charset=utf-8','resources','/__rr/light-novel/review.css'),
                    ('product-spec','docs/product_final_state_spec.md','text/plain; charset=utf-8','resources','/__rr/v1/resources/product-spec')]
            resources=[];routes={'pages':[],'resources':[]}
            for identifier,relative,mime,group,url in assets:
                raw=(root/relative).read_bytes();(build/identifier).write_bytes(raw)
                resources.append(dict(id=identifier,sha256=digest(raw),size=len(raw),content_type=mime,mode='readonly',preview_version='rr-ln-v1'))
                routes[group].append(dict(method='GET',path=url,resource_id=identifier))
            manifest=dict(schema=1,project_id='light-novel',source=dict(commit='1'*40,build_id='2'*64,dirty=False),
                          page_paths=['/__rr/light-novel/'],resources=resources,routes=routes)
            patched=patch('workbench.rr_review.runtime.BUILD',build);patched.start();self.addCleanup(patched.stop)
            runtime=Runtime.__new__(Runtime)
            runtime.manifest_bytes=canonical(manifest)
            runtime.manifest=loads(runtime.manifest_bytes)
            runtime.store=Store(Path(temporary)/'rr')
            catalogue = patch('workbench.rr_review.reader.stable', return_value={'books': []})
            catalogue.start()
            self.addCleanup(catalogue.stop)
            class Fixture(BaseHTTPRequestHandler):
                def log_message(self,*_): pass
                def do_GET(self): self.respond()
                def do_POST(self): self.respond()
                def respond(self):
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        status,data,mime=runtime.dispatch(self.command,self.path,self.rfile.read(length),self.headers.get('Content-Type'),'a'*64)
                    except Refused as error:
                        status,data,mime=error.status,canonical({'error':error.code}),'application/json'
                    self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            host_browser=os.environ.get('LN_RR_HOST_BROWSER')=='1'
            public_socket=Path('/tmp/rr-public-fixture.sock')
            if host_browser:
                class UnixFixture(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
                    daemon_threads=True
                server=UnixFixture(str(public_socket),Fixture)
                public_socket.chmod(0o600)
                socket_identity=(public_socket.stat().st_dev,public_socket.stat().st_ino)
            else:
                server=ThreadingHTTPServer(('127.0.0.1',0),Fixture)
            thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                if host_browser:
                    # A single fixed host helper watches this public fixture;
                    # the isolated test cannot submit a command, path or URL.
                    report_file=Path('/tmp/rr-browser-result.json')
                    deadline=time.monotonic()+75
                    while not report_file.exists():
                        self.assertLess(time.monotonic(),deadline,'public browser result unavailable')
                        time.sleep(.05)
                    fd=os.open(report_file,os.O_RDONLY|os.O_NOFOLLOW)
                    with os.fdopen(fd,'rb') as source:
                        result_data=loads(source.read(131073))
                    self.assertEqual(result_data['schema'],1)
                    self.assertEqual(result_data['nonce'],os.environ['LN_RR_BROWSER_NONCE'])
                    self.assertEqual(result_data['script_sha256'],os.environ['LN_RR_BROWSER_SCRIPT_SHA'])
                    result=SimpleNamespace(**result_data)
                else:
                    result=subprocess.run(['node','tests/rr_browser.cjs',f'http://127.0.0.1:{server.server_port}'],capture_output=True,text=True,timeout=40)
                self.assertEqual(result.returncode,0,result.stderr)
                report=loads(result.stdout.strip().encode());self.assertTrue(report['reload_query']);print(result.stdout.strip())
                # Same feedback + exact attachment now read by the actual project Owner CLI.
                identity=report['feedback_id'];read_file=Path(temporary)/'read.json'
                base=['.venv/bin/python','scripts/rr_owner.py','--state',str(runtime.store.directory)]
                for args in (['read',identity,'--output',str(read_file)],['ack',identity,'--read-file',str(read_file)],['result',identity,'--revision','1','--description','PUBLIC fixture processed']):
                    done=subprocess.run(base+args,capture_output=True,text=True,timeout=5,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
                    self.assertEqual(done.returncode,0,done.stderr)
                self.assertEqual(runtime.store.get(identity)['state'],'processed')
            finally:
                server.shutdown();server.server_close();thread.join(timeout=3)
                self.assertFalse(thread.is_alive())
                runtime.store.close()
                if host_browser:
                    self.assertEqual((public_socket.stat().st_dev,public_socket.stat().st_ino),socket_identity)
                    public_socket.unlink()
