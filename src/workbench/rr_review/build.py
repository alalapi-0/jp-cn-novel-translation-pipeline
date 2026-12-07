"""Freeze explicit engineering inputs from one captured byte snapshot."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import subprocess
import time
from .core import PROJECT, Directory, canonical, digest, plain_file, check, identity, Refused
from .runtime import ROOT, BUILD

# Unknown present or future package files never enter the publication manifest.
INPUTS = (
    'src/workbench/__init__.py',
    'src/workbench/project_registry.py',
    'src/workbench/project_id.py',
    'src/workbench/rr_review/__init__.py',
    'src/workbench/rr_review/core.py',
    'src/workbench/rr_review/runtime.py',
    'src/workbench/rr_review/build.py',
    'src/workbench/rr_review/reader.py',
    'data/examples/review_glossary.fixture.json',
    'src/assets/__init__.py',
    'src/assets/asset_safety_validator.py',
    'src/assets/config.py',
    'src/assets/knowledge.py',
    'src/assets/loader.py',
    'src/assets/model_assisted_extractor.py',
    'src/assets/rule_based_extractor.py',
    'src/assets/runner.py',
    'src/assets/translation_memory.py',
    'src/assets/types.py',
    'src/providers/__init__.py',
    'src/providers/cost_guard.py',
    'src/providers/dry_run_provider.py',
    'src/providers/fake_provider.py',
    'src/providers/registry.py',
    'src/providers/router_provider.py',
    'src/providers/tokens.py',
    'src/providers/types.py',
    'src/quality_review/__init__.py',
    'src/quality_review/checkers.py',
    'src/quality_review/runner.py',
    'src/quality_review/types.py',
    'src/quality_review/workbench_adapter.py',
    'src/translation/__init__.py',
    'src/translation/source_versions.py',
    'src/workbench/review_state.py',
    'src/workbench/rr_review/review.html',
    'src/workbench/rr_review/review.js',
    'src/workbench/rr_review/review.css',
    'scripts/rr_owner.py',
    'deploy/rr/light-novel-rr.service',
    'docs/product_final_state_spec.md',
)
MAX_SECONDS = 20

@contextmanager
def execution_limit(seconds):
    # The standalone Owner build has a real wall-clock boundary, including I/O.
    # Never replace an existing caller's alarm or silently remove that boundary.
    check(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), 503, 'build_timer_in_use')
    previous = signal.getsignal(signal.SIGALRM)
    def expired(*_):
        raise Refused(503, 'build_deadline')
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)

def build(artifacts=()):
    with execution_limit(MAX_SECONDS):
        return _build(artifacts)

def _build(artifacts):
    deadline = time.monotonic() + MAX_SECONDS
    def remaining():
        value = deadline - time.monotonic()
        check(value > 0, 503, 'build_deadline')
        return min(3.0, value)
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, timeout=remaining())
    commit = git('rev-parse', 'HEAD').decode().strip()
    dirty = bool(git('status', '--porcelain', '--untracked-files=normal'))
    data = {
        'review-page': ('src/workbench/rr_review/review.html', 'text/html; charset=utf-8', 'readonly', '/__rr/light-novel/'),
        'review-js': ('src/workbench/rr_review/review.js', 'text/javascript; charset=utf-8', 'readonly', '/__rr/light-novel/review.js'),
        'review-css': ('src/workbench/rr_review/review.css', 'text/css; charset=utf-8', 'readonly', '/__rr/light-novel/review.css'),
        'product-spec': ('docs/product_final_state_spec.md', 'text/plain; charset=utf-8', 'original', '/__rr/v1/resources/product-spec'),
    }
    paths = list(INPUTS)
    check(len(artifacts) <= 32, 413, 'build_limit')
    for index, name in enumerate(artifacts):
        path = Path(name)
        check(path.is_absolute() and path.parent == ROOT / '.local/rr-approved'
              and '..' not in path.parts)
        mime = {'.md':'text/plain; charset=utf-8', '.txt':'text/plain; charset=utf-8',
                '.pdf':'application/pdf', '.png':'image/png', '.jpg':'image/jpeg',
                '.webp':'image/webp'}.get(path.suffix.lower())
        check(mime is not None)
        relative = path.relative_to(ROOT).as_posix()
        check(relative not in paths)
        paths.append(relative)
        identifier = 'artifact-' + str(index)
        data[identifier] = (relative, mime, 'original', '/__rr/v1/resources/' + identifier)

    with Directory(ROOT) as root, Directory(BUILD.parent) as parent:
        # plain_file walks the complete ancestor chain with O_DIRECTORY/NOFOLLOW.
        # Every resource and input digest below comes from these SAME bytes.
        captured = {}
        for name in paths:
            remaining(); captured[name] = plain_file(ROOT / name, 262144)
        inputs = {name:digest(raw) for name,raw in captured.items()}
        source = {'commit':commit, 'build_id':digest(canonical(inputs)), 'dirty':dirty}
        resources, pages = [], []
        routes = {'pages':[], 'resources':[], 'data':[], 'feedback':[]}
        outputs = {}
        for identifier, (name, mime, mode, url) in data.items():
            raw = captured[name]
            resources.append(dict(id=identifier, sha256=digest(raw), size=len(raw),
                                  content_type=mime, mode=mode, preview_version='rr-ln-v1'))
            group = 'pages' if identifier == 'review-page' else 'resources'
            routes[group].append(dict(method='GET', path=url, resource_id=identifier))
            if group == 'pages':
                pages.append(url)
            outputs[identifier] = raw
        routes['data'] = [dict(method='GET', path='/api/novel/review',
                               query=dict(required={}, optional={})),
                          dict(method='GET', path='/api/novel/history',
                               query=dict(required={}, optional={'book':'id'}))]
        routes['feedback'] = [
            {'method':'POST', 'path':'/__rr/v1/feedback'},
            {'method':'GET', 'path':'/__rr/v1/feedback/{feedback_id}'},
            {'method':'GET', 'path':'/__rr/v1/feedback/by-request/{client_request_id}'},
            {'method':'GET', 'path':'/__rr/v1/feedback/{feedback_id}/attachments/{attachment_id}'},
        ]
        manifest = dict(schema=1, project_id=PROJECT, source=source, page_paths=pages,
                        resources=resources, transport={'websocket':False, 'sse':False},
                        purpose='Daily catalogue, parallel reading, quality issues and project feedback', routes=routes)
        outputs['inventory.json'] = canonical({'inputs':inputs})
        # Completion manifest is written LAST, only after all input/Git checks.
        outputs['manifest.json'] = canonical(manifest)
        check(sum(map(len, outputs.values())) < 1048576, 413, 'build_limit')
        for name, raw in captured.items():
            remaining()
            check(plain_file(ROOT / name, 262144) == raw, 409, 'build_input_changed')
        check(git('rev-parse', 'HEAD').decode().strip() == commit, 409, 'build_head_changed')
        root.validate(); parent.validate(); remaining()
        os.mkdir(BUILD.name, 0o700, dir_fd=parent.fd)  # Existing builds never adopted.
        with Directory(BUILD) as destination:
            check(identity(os.stat(BUILD.name, dir_fd=parent.fd, follow_symlinks=False)) ==
                  identity(os.fstat(destination.fd)), 503, 'build_directory_changed')
            for name, raw in outputs.items():
                if name == 'manifest.json':
                    for source_name, source_raw in captured.items():
                        remaining()
                        check(plain_file(ROOT / source_name, 262144) == source_raw, 409, 'build_input_changed')
                    check(git('rev-parse', 'HEAD').decode().strip() == commit, 409, 'build_head_changed')
                remaining(); root.validate(); parent.validate(); destination.validate()
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                             0o600, dir_fd=destination.fd)
                with os.fdopen(fd, 'wb') as out:
                    out.write(raw); out.flush(); os.fsync(out.fileno())
            os.fsync(destination.fd)
            root.validate(); parent.validate(); destination.validate(); remaining()
    receipt = {'source':source, 'manifest_sha256':digest(outputs['manifest.json']),
               'files':{k:{'sha256':digest(v), 'bytes':len(v)} for k,v in outputs.items()}}
    print(canonical(receipt).decode())
    return receipt

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--artifact', action='append', default=[])
    try:
        build(parser.parse_args().artifact)
    except (Refused, OSError, subprocess.SubprocessError) as error:
        # No input contents, credentials or subprocess output in error diagnostics.
        print(canonical({'error':error.code if isinstance(error, Refused) else 'build_failed'}).decode())
        raise SystemExit(1)
