"""Offline privacy, login and teardown tests using synthetic devices only."""
import contextlib, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, call
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import bridge as b
import background

DEV=dict(id='testA',name='lab',online=True,platform='Windows')
ROW=dict(deviceId='testA',deviceName='lab',isOnline=True,platform='Windows')
SESSION='uuf-'+12*'a'+'-1'


class SessionTests(unittest.TestCase):
    def test_require_login_before_list(self):
        for status in ({},{'isLoggedIn':False},{'isLoggedIn':'true'}):
            with patch('bridge.query',return_value=status) as q:
                with self.assertRaises(ValueError):b.devices('cli')
                q.assert_called_once_with('cli','status')

    def test_untrusted_client_rejected(self):
        with patch('bridge.subprocess.run',return_value=MagicMock(returncode=3,stdout=b'')), \
             patch.dict(os.environ,UU_BRIDGE_CLI='fake.exe'):
            with self.assertRaises(ValueError):b.cli_path()

    def test_live_list(self):
        for items,total in [([ROW],2),([ROW,ROW],2),([dict(ROW,isOnline=1)],1),([dict(ROW,deviceId='-a')],1)]:
            with patch('bridge.query',side_effect=[dict(isLoggedIn=True),dict(items=items,total=total)]):
                with self.assertRaises(ValueError):b.devices('cli')
        with patch('bridge.query',side_effect=[dict(isLoggedIn=True),dict(items=[ROW],total=1)]):
            self.assertEqual(b.devices('cli'),[DEV])

    def test_alias_cannot_grant_access(self):
        with self.assertRaises(ValueError):b.resolve([], 'alias',{'alias':'testA'})

    def test_devices_redacts_ids(self):
        report={}
        with patch('bridge.devices',return_value=[DEV]):
            b._dispatch(b.parser().parse_args(['devices']),report,'cli',MagicMock())
        self.assertNotIn(DEV['id'],json.dumps(report))

    def test_device_revoked_before_connect(self):
        with patch('bridge.devices',return_value=[]),patch('bridge.Remote') as remote,contextlib.ExitStack() as stack:
            with self.assertRaises(ValueError):b._connect(stack,'cli',DEV,'a'*32,MagicMock(),{})
            remote.assert_not_called()

    def test_existing_session_preserved(self):
        with patch('bridge.devices',return_value=[DEV]),patch('bridge.Remote') as remote, \
             patch('bridge.terminal_present',return_value=True),patch('bridge.release_session') as close,contextlib.ExitStack() as stack:
            with self.assertRaises(ValueError):b._connect(stack,'cli',DEV,'a'*32,MagicMock(),{})
            remote.assert_not_called()
            close.assert_not_called()

    def test_close_only_own_session(self):
        other={'name':'personal'}
        report={}
        with patch('bridge.devices',return_value=[DEV]),patch('bridge.query',side_effect=[
                dict(items=[other,{'name':SESSION}]),{},dict(items=[other])]) as q:
            b.release_session('cli',DEV,SESSION,report)
            self.assertEqual(q.call_args_list,[call('cli','term','-d','testA','ls'),
                call('cli','term','-d','testA','kill',SESSION),call('cli','term','-d','testA','ls')])
        self.assertEqual(report['terminal_release'],'closed')

    def test_close_fails_when_still_present(self):
        report={}
        with patch('bridge.devices',return_value=[DEV]),patch('bridge.query',return_value=dict(items=[SESSION])):
            with self.assertRaises(ValueError):b.release_session('cli',DEV,SESSION,report)
        self.assertEqual(report['terminal_release'],'unconfirmed')

    def test_similar_session_is_not_ours(self):
        with patch('bridge.query',return_value=dict(items=[dict(name=SESSION+'-other')])):
            self.assertFalse(b.terminal_present('cli','testA',SESSION))

    def test_busy_remote_kept_intact(self):
        with patch('bridge.subprocess.run',return_value=MagicMock(returncode=127)) as run:
            with self.assertRaisesRegex(RuntimeError,'remote control'):
                b.terminal_present('cli','testA',SESSION)
            self.assertEqual(run.call_count,1)
            self.assertIn('ls',run.call_args.args[0])

    def test_failed_handshake_and_cancel_release(self):
        for start_error in (True,False):
            report={}
            with patch('bridge.devices',return_value=[DEV]),patch('bridge.terminal_present',return_value=False), \
                 patch('bridge.Remote') as remote:
                if start_error:remote.return_value.__enter__.side_effect=KeyboardInterrupt
                with self.assertRaises(KeyboardInterrupt),contextlib.ExitStack() as stack:
                    b._connect(stack,'cli',DEV,'a'*32,MagicMock(),report)
                    raise KeyboardInterrupt()
                self.assertEqual(report['terminal_release'],'closed')

    def test_receipt_requires_clean_exit(self):
        args=b.parser().parse_args(['pull','--device','lab','--source',r'C:\src','--dest',r'C:\dest'])
        for release in ('closed','unconfirmed','busy','preserved'):
            report={}
            def transfer(*args):
                report.update(peer_monitor_closed=True,panel_release=release,stage='verified',cleanup_errors=[])
            with tempfile.TemporaryDirectory() as home,patch.dict(os.environ,LOCALAPPDATA=home), \
                patch('bridge.exclusive',contextlib.nullcontext),patch('bridge.devices',return_value=[DEV]), \
                patch('bridge.terminal_present',return_value=False),patch('bridge.Remote'),patch('wire.peer_watch',return_value=contextlib.nullcontext(lambda:None)),patch('bridge.transfer',transfer):
                with (contextlib.nullcontext() if release=='closed' else self.assertRaises(ValueError)):
                    b._dispatch(args,report,'cli',MagicMock())
                self.assertEqual(report['terminal_release'],'closed')
                self.assertEqual(bool(report.get('disconnected')),release=='closed')

    def test_no_send_on_denied_guard(self):
        report={}
        with patch('background.subprocess.Popen') as popen,patch('background.subprocess.CREATE_NO_WINDOW',0,create=True):
            proc=popen.return_value.__enter__.return_value
            proc.stdout.readline.return_value=b'READY task\n'
            proc.poll.return_value=None
            proc.communicate.return_value=(b'',b'PANEL_RELEASE=closed\r\n')
            with self.assertRaises(ValueError):
                background.send('shell','lab',MagicMock(),MagicMock(side_effect=ValueError),report,10,job='task')
            proc.communicate.assert_called_once_with(timeout=12)
            self.assertEqual(report['panel_release'],'closed')
            self.assertNotIn('submitted',report)
