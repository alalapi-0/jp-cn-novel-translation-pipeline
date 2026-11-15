"""No-system-effect tests: every systemctl operation is an explicit mock."""
import importlib.util
import io
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

SCRIPT=Path(__file__).with_name('adopt_user_service.py')
spec=importlib.util.spec_from_file_location('ln_rr_adopt_candidate',SCRIPT)
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
# Only the test module uses the disposable checkout; production ROOT stays fixed.
a.ROOT=Path(__file__).resolve().parents[2]
a.TEMPLATE=a.ROOT/'deploy/rr/light-novel-rr.service'
a.STATE=a.ROOT/'.local/rr-light-novel'
a.REPORT=a.ROOT/'.local/rr-light-novel-adoption-result.json'
sys.path.insert(0,str(a.ROOT/'src'))
from workbench.rr_review.core import Directory,Refused

class Candidate(unittest.TestCase):
    def test_arguments_cannot_trigger_preflight_or_commands(self):
        with patch.object(sys,'argv',[str(SCRIPT),'--anything']),patch.object(a,'preflight') as preflight,patch.object(a.subprocess,'run') as run,contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(a.main(),1)
        self.assertEqual(json.loads(output.getvalue())['error'],'arguments_rejected')
        preflight.assert_not_called();run.assert_not_called()

    def test_unknown_target_symlink_mode_hash_and_hardlink_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'light-novel-rr.service'
            with patch.object(a,'TARGET',target),Directory(root) as parent:
                self.assertIsNone(a.target_bytes(parent))
                target.write_bytes(b'PUBLIC unknown')
                for mode in (0o644,0o600):
                    target.chmod(mode)
                    with self.assertRaises(a.Halt):a.target_bytes(parent)
                target.unlink();target.symlink_to(root/'elsewhere')
                with self.assertRaises(a.Halt):a.target_bytes(parent)
                target.unlink();target.write_bytes((a.ROOT/'deploy/rr/light-novel-rr.service').read_bytes());target.chmod(0o644)
                self.assertEqual(len(a.target_bytes(parent)),566)
                os.link(target,root/'other')
                with self.assertRaises(a.Halt):a.target_bytes(parent)

    def test_unknown_loaded_or_active_service_is_never_adopted(self):
        values=dict(LoadState='not-found',ActiveState='inactive',SubState='dead',MainPID='0',InvocationID='',NRestarts='0',UnitFileState='',FragmentPath='',DropInPaths='')
        render=lambda value:'\n'.join(k+'='+v for k,v in value.items())
        a.service_state(render(values),False)
        for change in ({'MainPID':'999'},{'ActiveState':'active'},{'FragmentPath':'/other'},{'DropInPaths':'/other.conf'},{'LoadState':'loaded'}):
            with self.assertRaises(a.Halt):a.service_state(render({**values,**change}),False)

    def test_only_fixed_commands_environment_timeout_and_no_retry(self):
        record={'commands':[]}
        with patch.object(a.subprocess,'run',return_value=subprocess.CompletedProcess([],1,b'',b'Operation not permitted')) as run:
            with self.assertRaises(a.Halt):a.run_command('reload',record)
        self.assertEqual(run.call_count,1)
        args,kwargs=run.call_args
        self.assertEqual(args[0],('/usr/bin/systemctl','--user','daemon-reload'))
        self.assertEqual(kwargs['timeout'],10)
        self.assertEqual(kwargs['env']['DBUS_SESSION_BUS_ADDRESS'],'unix:path=/run/user/1000/bus')
        self.assertEqual(record['commands'],[{'operation':'reload','category':'permission_denied','exit':1}])
        with patch.object(a.subprocess,'run') as run:
            with self.assertRaises(a.Halt):a.run_command('arbitrary',record)
            run.assert_not_called()
        with patch.object(a.subprocess,'run',side_effect=subprocess.TimeoutExpired('FIXED',10)) as run:
            with self.assertRaises(a.Halt):a.run_command('enable_start',record)
            self.assertEqual(run.call_count,1)

    def test_partial_effect_record_and_exact_target_reuse_with_mock_bus(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'light-novel-rr.service';report=root/'result.json'
            unit=(a.ROOT/'deploy/rr/light-novel-rr.service').read_bytes()
            ready={'unit':unit,'existing':False,'runtime':Mock()}
            inactive='\n'.join(k+'='+v for k,v in dict(LoadState='not-found',ActiveState='inactive',SubState='dead',MainPID='0',InvocationID='',NRestarts='0',UnitFileState='',FragmentPath='',DropInPaths='').items())
            replies=[subprocess.CompletedProcess([],0,inactive.encode(),b''),subprocess.CompletedProcess([],1,b'',b'Operation not permitted')]
            record={'schema':1,'project_id':'light-novel','stage':'arguments','status':'stopped','error':None,'commands':[],'effects':{'unit_created':False}}
            # Directory scope is a private fixture; real safe_directory never relaxed.
            with patch.object(a,'TARGET',target),patch.object(a,'REPORT',report),patch.object(a,'safe_directory',side_effect=lambda path:Directory(path)),patch.object(a,'preflight',return_value=ready),patch.object(a.subprocess,'run',side_effect=replies) as run:
                self.assertEqual(a.adopt(record),1)
                self.assertEqual(run.call_count,2)
            self.assertEqual(target.read_bytes(),unit)
            saved=json.loads(report.read_bytes())
            self.assertTrue(saved['effects']['unit_created'])
            self.assertEqual(saved['stage'],'reload')
            self.assertEqual(saved['error'],'command_permission_denied')
            with patch.object(a,'TARGET',target),Directory(root) as parent:
                self.assertEqual(a.target_bytes(parent),unit)

    def test_fixed_success_sequence_keeps_all_remote_qualifications_false(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'light-novel-rr.service';report=root/'result.json'
            ready={'unit':a.TEMPLATE.read_bytes(),'existing':False,'runtime':Mock()}
            values=dict(LoadState='not-found',ActiveState='inactive',SubState='dead',MainPID='0',InvocationID='',NRestarts='0',UnitFileState='',FragmentPath='',DropInPaths='')
            render=lambda fields:'\n'.join(key+'='+value for key,value in fields.items()).encode()
            active={**values,'LoadState':'loaded','ActiveState':'active','SubState':'running','MainPID':'123','InvocationID':'a'*32,'UnitFileState':'enabled','FragmentPath':str(target)}
            outputs=[render(values),b'',b'',render(active),b'enabled\n']
            replies=[subprocess.CompletedProcess([],0,raw,b'') for raw in outputs]
            record={'schema':1,'project_id':'light-novel','stage':'arguments','status':'stopped','error':None,'commands':[],'effects':{'unit_created':False},'fd_qualified':False,'chrome_qualified':False,'agent_qualified':False}
            with patch.object(a,'TARGET',target),patch.object(a,'REPORT',report),patch.object(a,'safe_directory',side_effect=lambda path:Directory(path)),patch.object(a,'preflight',return_value=ready),patch.object(a.subprocess,'run',side_effect=replies) as run:
                self.assertEqual(a.adopt(record),0)
                self.assertEqual([call.args[0] for call in run.call_args_list],[a.COMMANDS[name] for name in ('show_before','reload','enable_start','show_after','is_enabled')])
            result=json.loads(report.read_bytes())
            self.assertEqual(result['status'],'service_active_unqualified')
            self.assertFalse(result['fd_qualified'] or result['chrome_qualified'] or result['agent_qualified'])

class PrivateAnchor(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.physical=Path(self.tmp.name)
        self.logical=Path('/home/alalapi/.config/systemd/user')
        for name,mode in [('home',0o755),('home/alalapi',0o750),('home/alalapi/.config',0o700),('home/alalapi/.config/systemd',0o775),('home/alalapi/.config/systemd/user',0o775)]:
            path=self.physical/name;path.mkdir();path.chmod(mode)
        physical=self.physical
        # Map fixture FDs to the exact logical Owner path, retaining real
        # Directory validation of every physical ancestor/mode/owner/link.
        class MappedDirectory:
            def __init__(self,path):
                logical=Path(path);actual=physical/logical.relative_to('/')
                self.real=Directory(actual)
                self.names=list(logical.parts[1:])
                actual_nodes=[physical.joinpath(*self.names[:i]) for i in range(1,len(self.names)+1)]
                self.fds=[self.real.fds[len(physical.parts)-1]]+[self.real.fds[len(node.parts)-1] for node in actual_nodes]
                self.fd=self.fds[-1]
            def validate(self):self.real.validate()
            def close(self):self.real.close()
            def __enter__(self):return self
            def __exit__(self,*_):self.close()
        self.patcher=patch('workbench.rr_review.core.Directory',MappedDirectory)
        self.patcher.start();self.addCleanup(self.patcher.stop)

    def test_exact_private_0775_nodes_pass_without_chmod(self):
        with a.safe_directory(self.logical) as directory:directory.validate()
        self.assertEqual((self.physical/'home/alalapi/.config/systemd').stat().st_mode&0o777,0o775)

    def test_anchor_0750_0770_wrong_owner_and_mode_change_rejected(self):
        import stat
        anchor=self.physical/'home/alalapi/.config'
        for mode in (0o750,0o770):
            anchor.chmod(mode)
            with self.assertRaises(a.Halt):a.safe_directory(self.logical)
        anchor.chmod(0o700)
        real_fstat=os.fstat
        def wrong_owner(fd):
            info=real_fstat(fd)
            if info.st_ino==anchor.stat().st_ino:
                fields=list(info);fields[4]=65534;return os.stat_result(fields)
            return info
        with patch.object(a.os,'fstat',side_effect=wrong_owner):
            with self.assertRaises((a.Halt,Refused)):a.safe_directory(self.logical)
        with a.safe_directory(self.logical) as directory:
            anchor.chmod(0o750)
            with self.assertRaises(Refused):directory.validate()

    def test_link_and_group_write_outside_two_exact_nodes_rejected(self):
        anchor=self.physical/'home/alalapi/.config'
        anchor.rename(anchor.with_name('private'))
        anchor.symlink_to(anchor.with_name('private'))
        with self.assertRaises(Refused):a.safe_directory(self.logical)
        anchor.unlink();anchor.with_name('private').rename(anchor)
        extra=anchor/'other';extra.mkdir(mode=0o775);extra.chmod(0o775)
        with self.assertRaises(a.Halt):a.safe_directory(Path('/home/alalapi/.config/other'))

    def test_report_is_separate_and_existing_result_never_overwritten(self):
        self.assertEqual(a.REPORT,a.ROOT/'.local/rr-light-novel-adoption-result.json')
        self.assertNotEqual(a.REPORT.parent,a.STATE)
        # The real exclusive create is exercised in a public private fixture;
        # all prior system effects/native checks remain explicit mocks.
        report=self.physical/'already.json';report.write_bytes(b'PUBLIC existing')
        ready={'unit':a.TEMPLATE.read_bytes(),'existing':False,'runtime':Mock()}
        record={'stage':'initial','commands':[],'effects':{'unit_created':False}}
        with patch.object(a,'REPORT',report),patch.object(a,'preflight',return_value=ready),patch.object(a,'service_state'),patch.object(a,'run_command',return_value='') as command,patch.object(a,'safe_directory',side_effect=lambda path:Directory(path)):
            with self.assertRaises(FileExistsError):a.adopt(record)
        self.assertEqual(report.read_bytes(),b'PUBLIC existing')
        self.assertFalse(record['effects']['unit_created'])
        self.assertEqual(command.call_count,1) # only the mock initial show

class ParentFingerprint(unittest.TestCase):
    def test_actual_public_parent_inputs_frozen_and_drift_rejected(self):
        import importlib
        from workbench.rr_review.core import canonical,digest,identity,loads
        builder=importlib.import_module('workbench.rr_review.build')
        rt=importlib.import_module('workbench.rr_review.runtime')
        parents=('src/workbench/__init__.py','src/workbench/project_registry.py','src/workbench/project_id.py')
        self.assertEqual(len(builder.INPUTS),13)
        self.assertTrue(set(parents)<=set(builder.INPUTS))
        self.assertTrue(set(parents)<=set(a.EXPECTED))
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);destination=root/'deploy/rr/build'
            for name in builder.INPUTS:
                target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes((a.ROOT/name).read_bytes())
            def git(args,**_):return b'1'*40+b'\n' if args[1]=='rev-parse' else b'?? PUBLIC\n'
            with patch.object(builder,'ROOT',root),patch.object(builder,'BUILD',destination),patch.object(builder.subprocess,'check_output',side_effect=git),contextlib.redirect_stdout(io.StringIO()):builder.build()
            inventory=loads((destination/'inventory.json').read_bytes())
            self.assertEqual(len(inventory['inputs']),13)
            for name in parents:self.assertEqual(inventory['inputs'][name],digest((root/name).read_bytes()))
            runtime=rt.Runtime.__new__(rt.Runtime)
            runtime.root_identity=identity(root.lstat())
            runtime.manifest_bytes=(destination/'manifest.json').read_bytes();runtime.manifest=loads(runtime.manifest_bytes)
            runtime.inventory_bytes=(destination/'inventory.json').read_bytes();runtime.inventory=inventory
            profile={'schema':2,'task_id':'remote-project-review-v1','uid':996,'gid':984,'origin':rt.PROFILE_ORIGIN,'projects':{'light-novel':{'origin':rt.ORIGIN,'valid_from_unix':110}},'valid_from_unix':100,'expires_at_unix':200}
            policy={'schema':1,'projects':{'light-novel':{'asset_dir':None,'backend':None,'kind':'ssr','origin':rt.ORIGIN,'root':str(root),'routes':[]}}}
            def native(path):return profile if path==rt.PROFILE else policy
            with patch.object(rt,'ROOT',root),patch.object(rt,'BUILD',destination),patch.object(rt,'protected',side_effect=lambda path,*_,**__:Path(path).lstat()),patch.object(rt,'public_document',side_effect=native),patch.object(rt.time,'time',return_value=150),patch.object(rt.subprocess,'check_output',return_value=b'1'*40+b'\n'):
                self.assertEqual(runtime.current()['expires'],200)
                target=root/parents[1];target.write_bytes(target.read_bytes()+b'\n# PUBLIC fixture drift\n')
                with self.assertRaises(Refused) as error:runtime.current()
                self.assertEqual(error.exception.code,'source_changed')

if __name__=='__main__':unittest.main()
