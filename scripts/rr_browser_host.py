"""One frozen public RR fixture browser; never a general command bridge.

Only the browser runs on the host, with its own Chrome sandbox and profile.
Pytest, the HTTP fixture, business code and Owner CLI remain in the isolated view.
The host browser has host filesystem/network access: this is an explicit test
exception, not an OS-level claim that every process is offline or mount-isolated.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time


class PublicRRBrowser:
    def __init__(self, view: Path, scratch: Path, dependencies: Path, script_sha: str):
        self.view, self.scratch, self.dependencies = view, scratch, dependencies
        self.script = view / 'tests/rr_browser.cjs'
        self.script_sha = script_sha
        self.nonce = secrets.token_hex(24)
        self.socket = scratch / 'rr-public-fixture.sock'
        self.result = scratch / 'rr-browser-result.json'
        self.stop = threading.Event()
        self.process = None
        self.owned = {}
        self.thread = None
        self.receipt = {'mode': 'explicit-frozen-public-RR-host-browser', 'script_sha256': script_sha,
                        'host_browser_os_network_isolated': False,
                        'host_browser_mount_isolated': False,
                        'process_discovery': 'native Node handle and sampled PID/startticks descendants; not proof about never-observed detached descendants'}

    def __enter__(self):
        self.thread = threading.Thread(target=self._run, name='public-rr-browser')
        self.thread.start()
        return self

    @staticmethod
    def _identity(pid):
        try:
            values = Path(f'/proc/{pid}/stat').read_text().rsplit(') ', 1)[1].split()
            return int(values[19]), values[0]
        except (OSError, ValueError, IndexError):
            return None

    def _remember_children(self):
        if self.process is None:
            return
        pending = list(self.owned)
        if self.process.poll() is None:
            pending.append(self.process.pid)
        seen = set()
        while pending and len(seen) < 128:
            pid = pending.pop()
            if pid in seen:
                continue
            seen.add(pid)
            identity = self._identity(pid)
            if identity is None:
                continue
            if pid in self.owned and self.owned[pid] != identity[0]:
                continue
            self.owned.setdefault(pid, identity[0])
            try:
                pending.extend(map(int, Path(f'/proc/{pid}/task/{pid}/children').read_text().split()))
            except OSError:
                pass

    def _stop_owned(self):
        self._remember_children()
        for sig in (signal.SIGTERM, signal.SIGKILL):
            self._remember_children()
            for pid, start in self.owned.copy().items():
                identity = self._identity(pid)
                if identity is not None and identity[0] == start and identity[1] not in {'Z', 'X'}:
                    try:
                        os.kill(pid, sig)
                    except ProcessLookupError:
                        pass
            if self.process is not None:
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    continue
            time.sleep(.1)
        live = [pid for pid, start in self.owned.items()
                if (identity := self._identity(pid)) is not None
                and identity[0] == start and identity[1] not in {'Z', 'X'}]
        self.receipt['known_owned_processes'] = len(self.owned)
        self.receipt['known_owned_processes_exited'] = not live
        if live:
            raise RuntimeError('known owned browser process remained live')

    def _run(self):
        try:
            # No command/request channel: one fixed fixture socket starts one
            # frozen script, at most once, during this check's lifetime.
            deadline = time.monotonic() + 1200
            while not self.stop.wait(.05):
                if time.monotonic() >= deadline:
                    raise RuntimeError('public RR fixture did not start')
                try:
                    node = self.socket.lstat()
                except FileNotFoundError:
                    continue
                if not stat.S_ISSOCK(node.st_mode) or node.st_uid != os.getuid() or stat.S_IMODE(node.st_mode) != 0o600:
                    raise RuntimeError('unsafe public RR fixture socket')
                break
            else:
                return
            if self.stop.is_set():
                return
            if self.script.is_symlink() or hashlib.sha256(self.script.read_bytes()).hexdigest() != self.script_sha:
                raise RuntimeError('frozen public browser script changed')
            runtime = shutil.which('node')
            if not runtime:
                raise RuntimeError('Node runtime unavailable')
            # Chrome and AF_UNIX names need short paths. Reuse a checked disk cache,
            # and give Node only a descriptor to this check's scratch directory.
            profile_parent = Path(os.environ.get('LN_RR_HOST_TMPDIR', str(Path.home() / '.cache')))
            filesystem = subprocess.check_output(['findmnt', '-n', '-o', 'FSTYPE', '--target', str(profile_parent)], text=True, timeout=5).strip()
            if filesystem in {'', 'tmpfs', 'ramfs'} or len(str(profile_parent)) > 35:
                raise RuntimeError('short disk-backed browser profile location required')
            with tempfile.TemporaryDirectory(prefix='ln-rr-', dir=profile_parent) as child_temporary:
                child_tmp = Path(child_temporary)
                env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'LANG': 'C.UTF-8',
                       'HOME': str(child_tmp), 'TMPDIR': str(child_tmp),
                       'NODE_PATH': str(self.dependencies / 'node_modules'),
                       'LN_UI_CHROMIUM': os.environ.get('LN_UI_CHROMIUM', '/opt/google/chrome/chrome'),
                       'LN_PUBLIC_FIXTURE_NONCE': self.nonce,
                       'LN_RR_EVIDENCE_DIR': str(self.scratch / 'rr-browser-evidence')}
                descriptor = os.open(self.scratch, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    socket_alias = f'/proc/self/fd/{descriptor}/rr-public-fixture.sock'
                    self.process = subprocess.Popen([runtime, str(self.script), '--unix-fixture', socket_alias],
                        cwd=self.view, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        start_new_session=True, pass_fds=(descriptor,))
                    deadline = time.monotonic() + 65
                    while True:
                        self._remember_children()
                        if self.stop.is_set() or time.monotonic() >= deadline:
                            raise RuntimeError('public browser interrupted or timed out')
                        try:
                            stdout, stderr = self.process.communicate(timeout=.2)
                            break
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    try:
                        self._stop_owned()
                    finally:
                        os.close(descriptor)
            self.receipt['temporary_profile_removed'] = not child_tmp.exists()
            result = {'schema': 1, 'nonce': self.nonce, 'script_sha256': self.script_sha,
                      'returncode': self.process.returncode, 'stdout': stdout, 'stderr': stderr}
            self.receipt['browser_exit_code'] = self.process.returncode
            self._publish(result)
        except Exception as error:
            self._publish({'schema': 1, 'nonce': self.nonce, 'script_sha256': self.script_sha,
                           'returncode': 1, 'stdout': '', 'stderr': type(error).__name__ + ': ' + str(error)})

    def _publish(self, value):
        raw = json.dumps(value).encode()
        temporary = self.result.with_suffix('.tmp')
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, self.result)

    def __exit__(self, *_):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=8)
        if self.process is not None and self.process.poll() is None:
            self._stop_owned()
        if self.thread is not None:
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise RuntimeError('owned public browser worker remained live')
        self.receipt['owned_browser_process_exited'] = self.process is None or self.process.poll() is not None
        self.receipt['worker_exited'] = self.thread is None or not self.thread.is_alive()
