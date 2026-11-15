#!/usr/bin/env python3
"""Fixed light-novel Owner adoption candidate. No arguments or generic executor."""
import hashlib
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path('/home/alalapi/Projects/light-novel')
TARGET = Path('/home/alalapi/.config/systemd/user/light-novel-rr.service')
TEMPLATE = ROOT/'deploy/rr/light-novel-rr.service'
STATE = ROOT/'.local/rr-light-novel'
REPORT = ROOT/'.local/rr-light-novel-adoption-result.json'
CONFIG_ANCHOR = Path('/home/alalapi/.config')
PRIVATE_TARGET_PARENTS = (CONFIG_ANCHOR/'systemd', CONFIG_ANCHOR/'systemd/user')
EXPECTED = {
    'src/workbench/__init__.py':'83d9705f9feffa921db58e20ba53ce98009f8b74ee3e58c0c1657e46e560f0aa',
    'src/workbench/project_registry.py':'5ee3c95ff18dbc4062a8344957546f2699a037ac7210fa90eedb82a8ee9ebd77',
    'src/workbench/project_id.py':'6ccf96e2d60b7ce82cb62c9f1cf9a2aa49821efffecd4fc60f33a8e14e6c477e',
    'src/workbench/rr_review/core.py':'ca3671352065a27c59376fb973b0206f245bdc360c7c173c5b74ebb16f3e1d1a',
    'src/workbench/rr_review/runtime.py':'25f5d1f764b220d277a019d034c7b309c4c040dc1230854cd4e8d55fcfcb966e',
    'deploy/rr/build/manifest.json':'da2fdd26ca9c08355b4ede98fd4b0ffe5f5592ec18830b8447e0f5cbf7b18f8b',
    'deploy/rr/light-novel-rr.service':'c61b285a323ce66c03aa962d46ba84c372b829886c3d7a9214da3efa8e698301',
}
NATIVE = {
    '/var/lib/remote-project-review-v1/profile.json':'16f99df931d27e1111f98ccfd5039890aa5fd56a16dae6cb89b3ccf6e3229711',
    '/usr/local/lib/remote-project-review-v1/config/projects.json':'e13666f8ae73d530c5c15c6a37a8f740b316ce93f0ecb390f2a574477bcb58b7',
}
NAME = 'light-novel-rr.service'
PROPERTIES = 'LoadState,ActiveState,SubState,MainPID,InvocationID,NRestarts,UnitFileState,FragmentPath,DropInPaths'
COMMANDS = {
    'show_before':('/usr/bin/systemctl','--user','show',NAME,'--no-pager','--property='+PROPERTIES),
    'reload':('/usr/bin/systemctl','--user','daemon-reload'),
    'enable_start':('/usr/bin/systemctl','--user','enable','--now',NAME),
    'show_after':('/usr/bin/systemctl','--user','show',NAME,'--no-pager','--property='+PROPERTIES),
    'is_enabled':('/usr/bin/systemctl','--user','is-enabled',NAME),
}

class Halt(Exception):
    def __init__(self, code): self.code=code

def need(value, code):
    if not value: raise Halt(code)

def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':')).encode()

def safe_directory(path):
    from workbench.rr_review.core import Directory
    directory=Directory(path)
    try:
        # names/fds are the same opened NOFOLLOW chain, never a second path
        # lookup. The exception cannot extend beyond these two exact nodes.
        nodes = [Path('/')] + [Path('/').joinpath(*directory.names[:index])
                               for index in range(1, len(directory.names)+1)]
        infos = {node:os.fstat(fd) for node,fd in zip(nodes,directory.fds)}
        for node, info in infos.items():
            need(info.st_uid in (0,1000),'unsafe_parent')
            if info.st_mode & 0o022:
                anchor = infos.get(CONFIG_ANCHOR)
                need(node in PRIVATE_TARGET_PARENTS and info.st_uid==1000
                     and stat.S_IMODE(info.st_mode)==0o775 and anchor is not None
                     and anchor.st_uid==1000 and stat.S_IMODE(anchor.st_mode)==0o700,
                     'unsafe_parent')
        need(os.fstat(directory.fd).st_uid==1000,'wrong_parent_owner')
        directory.validate()  # Includes the private anchor's captured mode/owner.
        return directory
    except BaseException:
        directory.close();raise

def target_bytes(parent):
    from workbench.rr_review.core import plain_file
    try: info=os.stat(TARGET.name,dir_fd=parent.fd,follow_symlinks=False)
    except FileNotFoundError: return None
    need(stat.S_ISREG(info.st_mode) and info.st_uid==1000 and info.st_nlink==1
         and stat.S_IMODE(info.st_mode)==0o644,'unknown_unit')
    raw=plain_file(TARGET,566)
    need(len(raw)==566 and hashlib.sha256(raw).hexdigest()==EXPECTED['deploy/rr/light-novel-rr.service'],'unknown_unit')
    parent.validate()
    return raw

def preflight():
    """Read-only: no Store constructor, provider, sockets, bus or report writes."""
    need(os.getuid()==1000 and len(sys.argv)==1,'owner_or_arguments')
    # Verify frozen runtime before importing project code. Only owned fixed paths.
    for name,sha in EXPECTED.items():
        path=ROOT/name
        fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info=os.fstat(fd)
            need(stat.S_ISREG(info.st_mode) and info.st_uid==1000 and info.st_nlink==1
                 and info.st_size<=131072,'source_unavailable')
            raw=os.read(fd,131073)
            need(len(raw)==info.st_size and hashlib.sha256(raw).hexdigest()==sha,'source_drift')
        finally: os.close(fd)
    sys.path.insert(0,str(ROOT/'src'))
    from workbench.rr_review import runtime as rt
    from workbench.rr_review.core import Directory,identity,plain_file,canonical,digest,loads
    native=[rt.public_document(Path(path)) for path in NATIVE]
    for path,sha in NATIVE.items(): need(digest(plain_file(path,131072))==sha,'native_drift')
    need(type(native[0].get('projects')) is dict and type(native[1].get('projects')) is dict
         and len(native[0]['projects'])==6 and set(native[0]['projects'])==set(native[1]['projects']),'native_project_set')
    runtime=rt.Runtime.__new__(rt.Runtime)
    runtime.root_identity=identity(rt.protected(ROOT,1000,directory=True))
    runtime.manifest_bytes=plain_file(rt.BUILD/'manifest.json',131072)
    runtime.manifest=loads(runtime.manifest_bytes)
    runtime.inventory_bytes=plain_file(rt.BUILD/'inventory.json',131072)
    runtime.inventory=loads(runtime.inventory_bytes)
    need(digest(canonical(runtime.inventory['inputs']))==runtime.manifest['source']['build_id'],'inventory_drift')
    runtime.current()  # Native schema/task/UID/GID/origin/expiry/policy + source/HEAD.
    with Directory(STATE) as directory:
        info=os.fstat(directory.fd)
        need(info.st_uid==1000 and stat.S_IMODE(info.st_mode)==0o700,'unsafe_state')
        # Existing DBs require an independent Owner recovery check. Never open,
        # seed, truncate or infer empty feedback from metadata alone.
        need(os.listdir(directory.fd)==[],'existing_state_requires_review')
    with safe_directory(TARGET.parent) as parent:
        existing=target_bytes(parent)
    with safe_directory(REPORT.parent):
        need(not os.path.lexists(REPORT),'existing_result_requires_review')
    return {'unit':plain_file(TEMPLATE,566),'existing':existing is not None,'runtime':runtime}

def run_command(operation, record):
    need(operation in COMMANDS,'invalid_operation')
    try:
        result=subprocess.run(COMMANDS[operation],capture_output=True,timeout=10,check=False,
                              env={'HOME':'/home/alalapi','XDG_RUNTIME_DIR':'/run/user/1000',
                                   'DBUS_SESSION_BUS_ADDRESS':'unix:path=/run/user/1000/bus','LANG':'C'})
    except subprocess.TimeoutExpired:
        record['commands'].append({'operation':operation,'category':'timeout','exit':None})
        raise Halt('command_timeout') from None
    except OSError:
        record['commands'].append({'operation':operation,'category':'execution_denied','exit':None})
        raise Halt('command_unavailable') from None
    category='ok' if result.returncode==0 else ('permission_denied' if b'Operation not permitted' in result.stderr or b'Permission denied' in result.stderr else 'command_failed')
    record['commands'].append({'operation':operation,'category':category,'exit':result.returncode})
    need(result.returncode==0,'command_'+category)
    need(len(result.stdout)<=16384,'command_output_limit')
    return result.stdout.decode('utf-8','strict')

def service_state(text, existing):
    rows=text.splitlines();need(all('=' in row for row in rows),'unknown_service')
    values={row.split('=',1)[0]:row.split('=',1)[1] for row in rows}
    need(len(values)==len(rows) and set(values)==set(PROPERTIES.split(',')),'unknown_service')
    need(values['MainPID']=='0' and values['InvocationID']=='' and values['DropInPaths']==''
         and values['ActiveState']=='inactive' and values['SubState']=='dead'
         and values['NRestarts']=='0','unknown_service')
    if not existing:
        need(values['LoadState']=='not-found' and values['FragmentPath']=='' and values['UnitFileState']=='','unknown_service')
    else:
        need(values['LoadState']=='loaded' and values['FragmentPath']==str(TARGET)
             and values['UnitFileState'] in ('disabled','enabled'),'unknown_service')


def adopt(record):
    record['stage']='preflight'
    ready=preflight()
    need(len(ready['unit'])==566 and hashlib.sha256(ready['unit']).hexdigest()==EXPECTED['deploy/rr/light-novel-rr.service'],'source_drift')
    record['stage']='show_before'
    service_state(run_command('show_before',record),ready['existing'])
    # Freeze the report FD before the first effect; unknown reports are retained.
    with safe_directory(REPORT.parent) as report_parent:
        report_fd=os.open(REPORT.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o644,dir_fd=report_parent.fd)
        try:
            os.fchmod(report_fd,0o644)
            try:
                record['stage']='install_unit'
                ready['runtime'].current()
                with safe_directory(TARGET.parent) as parent:
                    previous=target_bytes(parent)
                    need((previous is not None)==ready['existing'],'unit_changed')
                    if previous is None:
                        fd=os.open(TARGET.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o644,dir_fd=parent.fd)
                        record['effects']['unit_created']=True
                        with os.fdopen(fd,'wb') as output:
                            os.fchmod(output.fileno(),0o644)
                            output.write(ready['unit']);output.flush();os.fsync(output.fileno())
                        parent.validate()
                        need(target_bytes(parent)==ready['unit'],'unit_changed')
                        os.fsync(parent.fd)
                for operation in ('reload','enable_start','show_after','is_enabled'):
                    record['stage']=operation
                    ready['runtime'].current()
                    with safe_directory(TARGET.parent) as parent:
                        need(target_bytes(parent)==ready['unit'],'unit_changed')
                    # A failed/timeout enable may already have effects: preserve
                    # "attempted", never roll back, retry, disable or kill.
                    record['effects'][operation]='attempted'
                    output=run_command(operation,record)
                    record['effects'][operation]='returned_zero'
                    if operation=='show_after':
                        fields=dict(line.split('=',1) for line in output.splitlines() if '=' in line)
                        need(fields.get('LoadState')=='loaded' and fields.get('FragmentPath')==str(TARGET)
                             and fields.get('DropInPaths')=='' and fields.get('ActiveState')=='active'
                             and fields.get('SubState')=='running' and fields.get('MainPID','').isdigit()
                             and int(fields['MainPID'])>0 and fields.get('NRestarts')=='0'
                             and re.fullmatch(r'[a-f0-9]{32}',fields.get('InvocationID',''))
                             and len(fields)==len(PROPERTIES.split(',')),'service_not_ready')
                        # Only bounded public state fields; no ExecStart/env/text.
                        record['service']={key:fields.get(key,'') for key in PROPERTIES.split(',')}
                    if operation=='is_enabled': need(output.strip()=='enabled','service_not_enabled')
                record['stage']='complete';record['status']='service_active_unqualified'
            except Halt as error:
                record['error']=error.code;record['status']='stopped'
            except Exception:
                record['error']='operation_failed';record['status']='stopped'
            finally:
                raw=encoded(record)
                with os.fdopen(report_fd,'wb',closefd=False) as output:
                    output.write(raw);output.flush();os.fsync(output.fileno())
                report_parent.validate()
                os.fsync(report_parent.fd)
        finally: os.close(report_fd)
    return 0 if record['status']=='service_active_unqualified' else 1

def main():
    record={'schema':1,'project_id':'light-novel','stage':'arguments','status':'stopped',
            'error':None,'commands':[],'effects':{'unit_created':False},
            'fd_qualified':False,'chrome_qualified':False,'agent_qualified':False}
    try:
        need(len(sys.argv)==1,'arguments_rejected')
        result=adopt(record)
    except Halt as error:
        record['error']=error.code;result=1
    except Exception:
        record['error']='preflight_unavailable';result=1
    print(encoded(record).decode())  # Fixed diagnostics only; no exception/command bodies.
    return result

if __name__=='__main__': raise SystemExit(main())
