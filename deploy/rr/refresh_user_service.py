#!/usr/bin/env python3
"""One fixed R095 Owner refresh; --status reads the public receipt only.

No credential/provider/Store access. No install, reload, retry or rollback.
Root must review the exact script before executing it on the native host.
"""
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

ROOT = Path('/home/alalapi/Projects/light-novel')
NAME = 'light-novel-rr.service'
UNIT = Path('/home/alalapi/.config/systemd/user') / NAME
BUILD = ROOT / 'deploy/rr/build'
ARCHIVE = ROOT / 'deploy/rr/build-r095-previous'
REPORT = ROOT / '.local/rr-light-novel-refresh-r095.json'
SOCKET = Path('/run/rr-projects/light-novel/browser.sock')
DB = ROOT / '.local/rr-light-novel/feedback.sqlite3'
HEAD = '6342df6138915d49fddc08cf7f3ec99c1f042be6'
ADOPT_SHA = '221d7bf3b3e95d6be63916874266e257205e4172e2f3e69a232e8aff4708b2b2'
OLD_PID, OLD_TICKS = 3626759, 132511585
OLD_INVOCATION = 'f2400b9846e846ba84afa81d7ab5baf1'
# Public, already captured old metadata; no DB descriptor/content is opened.
UNIT_NODE = (66306,12147504,1000,1000,0o644,stat.S_IFREG,566,1)
SOCKET_NODE = (28,192454,1000,984,0o660,stat.S_IFSOCK,0,1)
SOCKET_PARENT = (28,191814,1000,984,0o2750,stat.S_IFDIR)
BUILD_NODE = (66306,52297997,1000,1000,0o700,stat.S_IFDIR)
DB_NODE = (66306,53352148,1000,1000,0o600,stat.S_IFREG,24576,1)
OLD_BUILD = {
 'manifest.json':(1806,'da2fdd26ca9c08355b4ede98fd4b0ffe5f5592ec18830b8447e0f5cbf7b18f8b'),
 'inventory.json':(1324,'14dd3deb0ad399a6b8e24c3e23cccb23bcb2b71d6bcfc66b0b138c3bc7158f7c'),
 'review-page':(2378,'6281619d171e253323db6d758aed098705effcdcce974f9628be1ae36383f375'),
 'review-js':(3596,'b861643f26b5644adece82a89449263ba380bb25480d85e01bd3ddf656ca63aa'),
 'review-css':(960,'e467d15b671dfa96d4def4d7857a7ce476fe9c1d1335c205396627c16f3ded57'),
 'product-spec':(21607,'99182110cb4e3833b70c3448da6c611cb0e705be8cf0099a5aa3cd2abd6c6aa7'),
}
INPUTS = {
 'src/workbench/__init__.py':'83d9705f9feffa921db58e20ba53ce98009f8b74ee3e58c0c1657e46e560f0aa',
 'src/workbench/project_registry.py':'5ee3c95ff18dbc4062a8344957546f2699a037ac7210fa90eedb82a8ee9ebd77',
 'src/workbench/project_id.py':'6ccf96e2d60b7ce82cb62c9f1cf9a2aa49821efffecd4fc60f33a8e14e6c477e',
 'src/workbench/rr_review/__init__.py':'c0ed5afe37fc5609ed18eb7343d40bd6c76be964020740f85c0b795b4ee7ea02',
 'src/workbench/rr_review/core.py':'ca3671352065a27c59376fb973b0206f245bdc360c7c173c5b74ebb16f3e1d1a',
 'src/workbench/rr_review/runtime.py':'430fc8b844af48114838542d01a8e7750c6ae402dc027eea26ef79a22c1d54fa',
 'src/workbench/rr_review/build.py':'f790acaca12821dd09d93eea7b37d926d9a60f965fa1e73d2bb6caf88e96ec55',
 'src/workbench/rr_review/review.html':'6281619d171e253323db6d758aed098705effcdcce974f9628be1ae36383f375',
 'src/workbench/rr_review/review.js':'b861643f26b5644adece82a89449263ba380bb25480d85e01bd3ddf656ca63aa',
 'src/workbench/rr_review/review.css':'e467d15b671dfa96d4def4d7857a7ce476fe9c1d1335c205396627c16f3ded57',
 'scripts/rr_owner.py':'198cc6e942a45471e1173ad9370a37ff4d5ab70e506ba2f2d96a4992410382df',
 'deploy/rr/light-novel-rr.service':'c61b285a323ce66c03aa962d46ba84c372b829886c3d7a9214da3efa8e698301',
 'docs/product_final_state_spec.md':'30b4999936e7130d775785ae8e4c5e7db4691cf18e9674107927b732382a114a',
}
BASE_PROPERTIES = 'LoadState,ActiveState,SubState,MainPID,InvocationID,NRestarts,UnitFileState,FragmentPath,DropInPaths'
LIMITS = {'Restart':'no','NoNewPrivileges':'yes','RestrictAddressFamilies':'AF_UNIX',
          'MemoryMax':'100663296','MemorySwapMax':'0','CPUQuotaPerSecUSec':'200ms',
          'TasksMax':'8','LimitCORE':'0','WorkingDirectory':str(ROOT),'UMask':'0077','Type':'simple'}
PROPERTIES = BASE_PROPERTIES + ',' + ','.join(LIMITS)
ENV = {'HOME':'/home/alalapi','XDG_RUNTIME_DIR':'/run/user/1000',
       'DBUS_SESSION_BUS_ADDRESS':'unix:path=/run/user/1000/bus','LANG':'C',
       'PYTHONPATH':str(ROOT/'src'),'PYTHONDONTWRITEBYTECODE':'1'}
COMMANDS = {
 'show':('/usr/bin/systemctl','--user','show',NAME,'--no-pager','--property='+PROPERTIES),
 'stop':('/usr/bin/systemctl','--user','stop',NAME),
 'start':('/usr/bin/systemctl','--user','start',NAME),
 'build':('/usr/bin/python3','-B','-m','workbench.rr_review.build'),
 'head':('/usr/bin/git','rev-parse','HEAD'),
}

class Halt(Exception):
    def __init__(self, code): self.code = code

def need(ok, code):
    if not ok: raise Halt(code)

def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':')).encode()

def node(info):
    return (info.st_dev,info.st_ino,info.st_uid,info.st_gid,
            stat.S_IMODE(info.st_mode),stat.S_IFMT(info.st_mode),info.st_size,info.st_nlink)

def expect_node(path, expected):
    info = node(Path(path).lstat())
    need(info[:len(expected)] == expected,'node_preimage_changed')
    return info

def bootstrap_read(path, sha):
    """Bounded NOFOLLOW traversal before any project import; fixed public sources."""
    fds = [os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)]
    try:
        for part in Path(path).parts[1:-1]:
            fd = os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fds[-1])
            fds.append(fd)
            info = os.fstat(fd)
            need(info.st_uid in (0,1000) and not info.st_mode & 0o022,'unsafe_source_parent')
        fd = os.open(Path(path).name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=fds[-1])
        try:
            before = os.fstat(fd)
            need(stat.S_ISREG(before.st_mode) and before.st_uid==1000 and before.st_nlink==1
                 and not before.st_mode & 0o022 and before.st_size<=262144,'unsafe_source')
            raw = os.read(fd,262145)
            after = os.fstat(fd)
            need(node(before)==node(after) and before.st_mtime_ns==after.st_mtime_ns
                 and before.st_ctime_ns==after.st_ctime_ns and len(raw)==before.st_size
                 and hashlib.sha256(raw).hexdigest()==sha,'source_preimage_changed')
            return raw
        finally: os.close(fd)
    finally:
        for fd in reversed(fds): os.close(fd)

def dependencies():
    for name, sha in INPUTS.items(): bootstrap_read(ROOT/name,sha)
    bootstrap_read(ROOT/'deploy/rr/adopt_user_service.py',ADOPT_SHA)
    sys.path.insert(0,str(ROOT/'src'))
    from workbench.rr_review import runtime, build, core
    spec = importlib.util.spec_from_file_location('ln_rr_frozen_adopt',ROOT/'deploy/rr/adopt_user_service.py')
    adopt = importlib.util.module_from_spec(spec);spec.loader.exec_module(adopt)
    need(set(build.INPUTS)==set(INPUTS) and runtime.ROOT==ROOT and runtime.BUILD==BUILD
         and runtime.SOCKET==str(SOCKET),'program_binding_changed')
    return core, runtime, adopt

def command(operation):
    need(operation in COMMANDS,'unknown_operation')
    result = subprocess.run(COMMANDS[operation],cwd=ROOT,env=ENV,capture_output=True,
                            timeout=25 if operation=='build' else 10,check=False)
    need(result.returncode==0,'command_'+operation+'_failed')
    need(len(result.stdout)<=32768,'command_output_limit')
    return result.stdout.decode('utf-8','strict')

def inputs_current(ready):
    c = ready['core']
    for name, sha in INPUTS.items(): need(c.digest(c.plain_file(ROOT/name,262144))==sha,'source_changed')
    need(command('head').strip()==HEAD,'head_changed')

def registration(ready, allow_old=False):
    """Reuse runtime's real native validation, without Runtime.__init__/Store.

    Only the already-explained old source mismatch is allowed before rebuilding.
    Public documents and expiry are checked again after that early refusal.
    """
    c, rt, a = ready['core'],ready['runtime'],ready['adopt']
    documents = [rt.public_document(Path(p)) for p in a.NATIVE]
    for path, sha in a.NATIVE.items(): need(c.digest(c.plain_file(path,131072))==sha,'native_drift')
    r = rt.Runtime.__new__(rt.Runtime)
    r.root_identity = c.identity(rt.protected(ROOT,1000,directory=True))
    r.manifest_bytes = c.plain_file(BUILD/'manifest.json',131072)
    r.inventory_bytes = c.plain_file(BUILD/'inventory.json',131072)
    r.manifest, r.inventory = c.loads(r.manifest_bytes),c.loads(r.inventory_bytes)
    need(c.digest(c.canonical(r.inventory['inputs']))==r.manifest['source']['build_id'],'inventory_changed')
    need(r.manifest['source']['commit']==HEAD,'manifest_head_changed')
    try: r.current()
    except c.Refused as error:
        need(allow_old and error.code=='source_changed','runtime_registration_refused')
    need(documents==[rt.public_document(Path(p)) for p in a.NATIVE],'native_changed')
    profile, policy = documents
    need(set(profile['projects'])==set(policy['projects']) and len(profile['projects'])==6,'native_project_set')
    need(max(profile['valid_from_unix'],profile['projects']['light-novel']['valid_from_unix'])
         <=time.time()<profile['expires_at_unix'],'native_expired')
    return r

def unit_current(ready):
    with ready['adopt'].safe_directory(UNIT.parent) as parent:
        expect_node(UNIT,UNIT_NODE)
        need(ready['adopt'].target_bytes(parent) is not None,'unit_missing')

def old_build_current(ready):
    c = ready['core']
    captured = {}
    with c.Directory(BUILD) as directory:
        expect_node(BUILD,BUILD_NODE)
        need(set(os.listdir(directory.fd))==set(OLD_BUILD),'old_build_set_changed')
        for name,(size,sha) in OLD_BUILD.items():
            info = (BUILD/name).lstat()
            need(stat.S_ISREG(info.st_mode) and info.st_uid==1000 and info.st_gid==1000
                 and stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'old_build_node_changed')
            raw = c.plain_file(BUILD/name,262144)
            need(len(raw)==size and c.digest(raw)==sha,'old_build_preimage_changed')
            captured[name] = node(info)
        directory.validate()
    need(ready.get('old_files',captured)==captured,'old_build_nodes_changed')
    ready['old_files'] = captured

def service(phase):
    rows = command('show').splitlines()
    need(all('=' in row for row in rows),'service_output_invalid')
    values = dict(row.split('=',1) for row in rows)
    need(len(rows)==len(values) and set(values)==set(PROPERTIES.split(',')),'service_output_invalid')
    need(values['LoadState']=='loaded' and values['FragmentPath']==str(UNIT)
         and values['DropInPaths']=='' and values['UnitFileState']=='enabled'
         and values['NRestarts']=='0' and all(values[k]==v for k,v in LIMITS.items()),'unit_parameters_changed')
    if phase=='stopped':
        need(values['ActiveState']=='inactive' and values['SubState']=='dead' and values['MainPID']=='0','service_not_stopped')
    else:
        need(values['ActiveState']=='active' and values['SubState']=='running'
             and values['MainPID'].isdigit() and int(values['MainPID'])>0
             and re.fullmatch('[a-f0-9]{32}',values['InvocationID']),'service_not_running')
        if phase=='old':
            need(values['MainPID']==str(OLD_PID) and values['InvocationID']==OLD_INVOCATION,'old_instance_changed')
        else:
            need(values['InvocationID']!=OLD_INVOCATION,'old_instance_still_running')
    return values

def process(pid, ticks=None):
    base = Path('/proc')/str(pid)
    raw = (base/'stat').read_text()
    actual = int(raw.rsplit(') ',1)[1].split()[19])
    if ticks is not None: need(actual==ticks,'process_identity_changed')
    need((base/'cmdline').read_bytes()==b'/usr/bin/python3\0-m\0workbench.rr_review.runtime\0','process_command_changed')
    fields = dict(line.split(':',1) for line in (base/'status').read_text().splitlines() if ':' in line)
    need(fields['Uid'].split()==['1000']*4 and fields['Gid'].split()==['1000']*4
         and os.readlink(base/'cwd')==str(ROOT),'process_owner_or_root_changed')
    return actual

def original_gone():
    try: raw = (Path('/proc')/str(OLD_PID)/'stat').read_text()
    except FileNotFoundError: return
    need(int(raw.rsplit(') ',1)[1].split()[19])!=OLD_TICKS,'old_process_still_exists')

def rename_noreplace(parent_fd):
    libc = ctypes.CDLL(None,use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent_fd,BUILD.name.encode(),parent_fd,ARCHIVE.name.encode(),1):
        raise Halt('archive_rename_failed')
    os.fsync(parent_fd)

def preflight():
    need(os.getuid()==1000 and os.geteuid()==1000,'owner_required')
    c, rt, a = dependencies()
    ready = {'core':c,'runtime':rt,'adopt':a}
    need(hasattr(ctypes.CDLL(None),'renameat2'),'rename_noreplace_unavailable')
    inputs_current(ready);unit_current(ready);old_build_current(ready)
    need(all(os.access(path,os.X_OK) for path in ('/usr/bin/python3','/usr/bin/systemctl','/usr/bin/git')),
         'fixed_executable_unavailable')
    need(os.access(BUILD.parent,os.W_OK|os.X_OK,effective_ids=True),'build_parent_not_writable')
    need(not os.path.lexists(ARCHIVE),'archive_exists')
    with a.safe_directory(REPORT.parent):
        need(os.access(REPORT.parent,os.W_OK|os.X_OK,effective_ids=True),'receipt_parent_not_writable')
        need(not os.path.lexists(REPORT),'receipt_exists_use_status')
    with c.Directory(DB.parent): expect_node(DB,DB_NODE)
    rt.protected(DB.parent,1000,0o700,directory=True)
    rt.protected(SOCKET.parent,1000,0o2750,directory=True)
    expect_node(SOCKET.parent,SOCKET_PARENT);expect_node(SOCKET,SOCKET_NODE)
    service('old');process(OLD_PID,OLD_TICKS)
    registration(ready,allow_old=True)
    return ready

def recheck_before_stop(ready):
    inputs_current(ready);unit_current(ready);old_build_current(ready)
    registration(ready,allow_old=True)
    expect_node(DB,DB_NODE);expect_node(SOCKET.parent,SOCKET_PARENT);expect_node(SOCKET,SOCKET_NODE)
    need(not os.path.lexists(ARCHIVE),'archive_exists')
    service('old');process(OLD_PID,OLD_TICKS) # Last observation before fixed stop.

def clean_stale_socket(ready):
    # Caller has already verified manager stop and original PID/start-time exit.
    with ready['core'].Directory(SOCKET.parent) as parent:
        expect_node(SOCKET.parent,SOCKET_PARENT)
        try: current = os.stat(SOCKET.name,dir_fd=parent.fd,follow_symlinks=False)
        except FileNotFoundError: return 'already_absent'
        need(node(current)==SOCKET_NODE,'socket_replaced_preserved')
        parent.validate()
        os.unlink(SOCKET.name,dir_fd=parent.fd)
        os.fsync(parent.fd)
    return 'removed_exact_old_inode'

def archive_old(ready):
    old_build_current(ready)
    with ready['core'].Directory(BUILD.parent) as parent:
        need(not os.path.lexists(ARCHIVE),'archive_exists')
        parent.validate();rename_noreplace(parent.fd)
    expect_node(ARCHIVE,BUILD_NODE)

def verify_new_build(ready):
    inputs_current(ready)
    r = registration(ready)
    c = ready['core']
    need(r.inventory['inputs']==INPUTS,'new_inventory_changed')
    expected = {'manifest.json','inventory.json'} | {item['id'] for item in r.manifest['resources']}
    need(expected==set(OLD_BUILD),'new_build_set_changed')
    with c.Directory(BUILD) as parent:
        need(set(os.listdir(parent.fd))==expected,'new_build_set_changed')
        for item in r.manifest['resources']:
            raw = c.plain_file(BUILD/item['id'],262144)
            need(len(raw)==item['size'] and c.digest(raw)==item['sha256'],'new_resource_changed')
    return {'source':r.manifest['source'],'manifest_sha256':c.digest(r.manifest_bytes)}

def verify_new_service(ready):
    values = service('new')
    ticks = process(int(values['MainPID']))
    need(not (int(values['MainPID'])==OLD_PID and ticks==OLD_TICKS),'old_process_reused')
    deadline = time.monotonic()+3
    while True: # Bounded read-only readiness observation, never a start retry.
        try: info = SOCKET.lstat();break
        except FileNotFoundError:
            need(time.monotonic()<deadline,'new_socket_not_ready')
            time.sleep(0.05)
    actual = node(info)
    need(actual[2:6]==(1000,984,0o660,stat.S_IFSOCK) and actual[:2]!=SOCKET_NODE[:2]
         and actual[7]==1,'new_socket_invalid')
    expect_node(SOCKET.parent,SOCKET_PARENT);expect_node(DB,DB_NODE)
    unit_current(ready);verify_new_build(ready)
    need(service('new')==values and process(int(values['MainPID']),ticks)==ticks,'new_instance_changed')
    return {'pid':int(values['MainPID']),'start_ticks':ticks,'invocation_id':values['InvocationID'],
            'socket':list(actual),'db_metadata':list(DB_NODE)}

def refresh(ready, record, save):
    def step(name, action):
        record['stage'] = name
        record['events'].append({'step':name,'state':'attempted'})
        save() # Durable intent precedes each potentially effective action.
        value = action()
        record['events'][-1]['state'] = 'returned'
        save()
        return value
    step('recheck_before_stop',lambda:recheck_before_stop(ready))
    step('stop',lambda:command('stop'))
    step('confirm_stopped',lambda:(service('stopped'),original_gone()))
    record['socket_cleanup'] = step('clean_old_socket',lambda:clean_stale_socket(ready))
    step('recheck_inputs',lambda:(inputs_current(ready),unit_current(ready),registration(ready,True),expect_node(DB,DB_NODE)))
    step('archive_old_build',lambda:archive_old(ready))
    step('build',lambda:command('build'))
    record['build'] = step('verify_new_build',lambda:verify_new_build(ready))
    step('check_stopped_before_start',lambda:(unit_current(ready),service('stopped'),original_gone(),verify_new_build(ready),expect_node(DB,DB_NODE)))
    step('start',lambda:command('start'))
    record['service'] = step('verify_new_service',lambda:verify_new_service(ready))
    record['status'] = 'refreshed_unpublished_unqualified'
    record['stage'] = 'complete'
    save()

def read_status():
    # Does not import project modules or contact systemd/native registration.
    fds = [os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)]
    try:
        for name in REPORT.parts[1:-1]:
            fd = os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fds[-1])
            fds.append(fd)
            info = os.fstat(fd)
            need(info.st_uid in (0,1000) and not info.st_mode & 0o022,'unsafe_receipt_parent')
        fd = os.open(REPORT.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=fds[-1])
        fds.append(fd)
        info = os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_uid==1000 and info.st_nlink==1
             and stat.S_IMODE(info.st_mode)==0o644 and info.st_size<=32768,'unsafe_receipt')
        value = json.loads(os.read(fd,32769))
        need(value.get('schema')==1 and value.get('project_id')=='light-novel' and value.get('round')=='R095','unknown_receipt')
        need(set(value)<= {'schema','project_id','round','stage','status','error','events',
                          'published','fd_qualified','chrome_qualified','agent_qualified',
                          'socket_cleanup','build','service'},'unknown_receipt_fields')
        return value
    finally:
        for fd in reversed(fds): os.close(fd)

def main():
    record = {'schema':1,'project_id':'light-novel','round':'R095','stage':'preflight',
              'status':'stopped','error':None,'events':[],
              'published':False,'fd_qualified':False,'chrome_qualified':False,'agent_qualified':False}
    try:
        if sys.argv[1:]==['--status']:
            print(encoded(read_status()).decode());return 0
        need(len(sys.argv)==1,'arguments_rejected')
        ready = preflight()
        with ready['adopt'].safe_directory(REPORT.parent) as parent:
            fd = os.open(REPORT.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o644,dir_fd=parent.fd)
            try:
                os.fchmod(fd,0o644)
                captured = node(os.fstat(fd))[:6]
                def save():
                    parent.validate()
                    need(node(os.stat(REPORT.name,dir_fd=parent.fd,follow_symlinks=False))[:6]==captured,'receipt_replaced')
                    raw = encoded(record)
                    need(len(raw)<=32768,'receipt_limit')
                    os.lseek(fd,0,os.SEEK_SET)
                    offset=0
                    while offset<len(raw):
                        written = os.write(fd,raw[offset:])
                        need(written>0,'receipt_short_write')
                        offset+=written
                    os.ftruncate(fd,len(raw));os.fsync(fd);os.fsync(parent.fd)
                save()
                try: refresh(ready,record,save)
                except Exception as error:
                    record['error'] = error.code if isinstance(error,Halt) else 'operation_failed_outcome_requires_review'
                    record['status'] = 'stopped_requires_readonly_review'
                    save()
            finally: os.close(fd)
    except Exception as error:
        record['error'] = error.code if isinstance(error,Halt) else 'preflight_or_receipt_failed'
        record['status'] = 'stopped_requires_readonly_review'
    print(encoded(record).decode())
    return 0 if record['status']=='refreshed_unpublished_unqualified' else 1

if __name__=='__main__': raise SystemExit(main())
