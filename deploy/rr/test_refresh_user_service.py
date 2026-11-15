"""R095 narrow fixtures: fake manager, public temporary files, no native effects.

The stale-socket tests explicitly simulate only S_IFSOCK metadata on a real
private regular file; unlink/rename/identity changes are real. No AF_UNIX call,
profile/provider/Store/DB access, actual builder or actual service operation.
"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).with_name('refresh_user_service.py')
spec = importlib.util.spec_from_file_location('ln_rr_refresh_fixture',SCRIPT)
r = importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class FixtureDirectory:
    def __init__(self,path):
        self.path=Path(path)
        self.fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        self.before=(os.fstat(self.fd).st_dev,os.fstat(self.fd).st_ino)
    def validate(self):
        info=self.path.lstat()
        assert (info.st_dev,info.st_ino)==self.before
    def __enter__(self): return self
    def __exit__(self,*_): os.close(self.fd)

class Refresh(unittest.TestCase):
    def test_arguments_rejected_before_preflight(self):
        with patch.object(r.sys,'argv',[str(SCRIPT),'--other']),patch.object(r,'preflight') as preflight,patch.object(r,'command') as command,contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(r.main(),1)
        self.assertEqual(json.loads(output.getvalue())['error'],'arguments_rejected')
        preflight.assert_not_called();command.assert_not_called()

    def test_wrong_input_preimage_stops_before_manager_or_effects(self):
        with patch.object(r.os,'getuid',return_value=1000),patch.object(r.os,'geteuid',return_value=1000),patch.object(r,'dependencies',return_value=(Mock(),Mock(),Mock())),patch.object(r,'inputs_current',side_effect=r.Halt('source_changed')),patch.object(r,'command') as command,patch.object(r,'old_build_current') as old:
            with self.assertRaises(r.Halt): r.preflight()
        command.assert_not_called();old.assert_not_called()

    def test_metadata_preimage_replacement_is_refused(self):
        with tempfile.TemporaryDirectory(prefix='rr-refresh-') as temporary:
            path=Path(temporary)/'public';path.write_text('old')
            expected=r.node(path.lstat())
            path.rename(path.with_name('retained'));path.write_text('replacement')
            with self.assertRaises(r.Halt):r.expect_node(path,expected)
            self.assertEqual(path.read_text(),'replacement')

    def socket_case(self, replacement):
        with tempfile.TemporaryDirectory(prefix='rr-refresh-') as temporary:
            directory=Path(temporary);path=directory/'browser.sock'
            path.write_text('fake socket node; never a real socket')
            original_node=r.node
            captured=original_node(path.lstat())
            expected=(*captured[:5],stat.S_IFSOCK,*captured[6:])
            def synthetic_kind(info):
                value=original_node(info)
                return (*value[:5],stat.S_IFSOCK,*value[6:]) if value[:2]==captured[:2] else value
            ready={'core':Mock(Directory=FixtureDirectory)}
            if replacement:
                path.rename(directory/'retained')
                if replacement!='absent':path.write_text('replacement must survive')
            with patch.object(r,'SOCKET',path),patch.object(r,'SOCKET_PARENT',original_node(directory.lstat())[:6]),patch.object(r,'SOCKET_NODE',expected),patch.object(r,'node',side_effect=synthetic_kind):
                if replacement=='file':
                    with self.assertRaises(r.Halt):r.clean_stale_socket(ready)
                    self.assertEqual(path.read_text(),'replacement must survive')
                else:
                    self.assertEqual(r.clean_stale_socket(ready),'already_absent' if replacement else 'removed_exact_old_inode')
                    self.assertFalse(path.exists())

    def test_same_inode_stale_socket_cleanup(self): self.socket_case(None)
    def test_replacement_node_preserved(self): self.socket_case('file')
    def test_already_absent_socket_is_harmless(self): self.socket_case('absent')

    def sequence(self, fail=None):
        events=[]
        record={'stage':'preflight','status':'stopped','events':[]}
        def command(operation):
            events.append(operation)
            if operation==fail:raise r.Halt('injected_'+operation+'_failure')
        names=('recheck_before_stop','service','original_gone','clean_stale_socket',
               'inputs_current','unit_current','registration','expect_node',
               'archive_old','verify_new_build','verify_new_service')
        with contextlib.ExitStack() as stack:
            for name in names:
                stack.enter_context(patch.object(r,name,side_effect=lambda *args,_name=name,**kwargs:events.append(_name)))
            stack.enter_context(patch.object(r,'command',side_effect=command))
            if fail:
                with self.assertRaises(r.Halt):r.refresh({},record,lambda:None)
            else:r.refresh({},record,lambda:None)
        return events,record

    def test_fixed_success_order(self):
        events,record=self.sequence()
        self.assertEqual([e for e in events if e in ('stop','clean_stale_socket','archive_old','build','start','verify_new_service')],
                         ['stop','clean_stale_socket','archive_old','build','start','verify_new_service'])
        self.assertEqual(record['status'],'refreshed_unpublished_unqualified')
        self.assertTrue(all(e['state']=='returned' for e in record['events']))
        stop=events.index('stop');clean=events.index('clean_stale_socket')
        self.assertIn('service',events[stop+1:clean]);self.assertIn('original_gone',events[stop+1:clean])

    def test_stop_build_start_failure_never_retries_or_advances(self):
        for failure in ('stop','build','start'):
            with self.subTest(failure=failure):
                events,record=self.sequence(failure)
                self.assertEqual(events.count(failure),1)
                self.assertEqual(events[-1],failure)
                self.assertEqual(record['events'][-1],{'step':failure,'state':'attempted'})
                if failure=='stop':self.assertNotIn('clean_stale_socket',events)
                if failure=='build':self.assertNotIn('start',events)
                self.assertNotIn('verify_new_service',events)

    def test_archive_never_overwrites_existing_directory(self):
        with tempfile.TemporaryDirectory(prefix='rr-refresh-') as temporary:
            parent=Path(temporary);build=parent/'build';archive=parent/'previous'
            build.mkdir();archive.mkdir();(build/'old').write_text('old');(archive/'other').write_text('preserve')
            with patch.object(r,'BUILD',build),patch.object(r,'ARCHIVE',archive),FixtureDirectory(parent) as directory:
                with self.assertRaises(r.Halt):r.rename_noreplace(directory.fd)
            self.assertEqual((build/'old').read_text(),'old')
            self.assertEqual((archive/'other').read_text(),'preserve')

    def test_no_arbitrary_command_and_status_has_no_execution_path(self):
        with patch.object(r.subprocess,'run') as run:
            with self.assertRaises(r.Halt):r.command('reload')
            run.assert_not_called()
        receipt={'schema':1,'project_id':'light-novel','round':'R095','stage':'start','status':'stopped_requires_readonly_review'}
        with patch.object(r.sys,'argv',[str(SCRIPT),'--status']),patch.object(r,'read_status',return_value=receipt),patch.object(r,'preflight') as preflight,patch.object(r,'command') as command,contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(r.main(),0)
        self.assertEqual(json.loads(output.getvalue()),receipt)
        preflight.assert_not_called();command.assert_not_called()

if __name__=='__main__':unittest.main()
