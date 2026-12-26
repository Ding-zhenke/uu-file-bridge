"""Local tests for the opt-in diagnostic. Never open UU or elevate."""
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import bridge
import route_check as route

class IsolationTests(unittest.TestCase):
    def args(self,*flags):
        return bridge.parser().parse_args(['route-check',*flags])

    def test_source_integrity(self):
        cs=(route.HELPER/'UUIsolation.cs').read_bytes().replace(b'\r\n',b'\n')
        self.assertEqual(hashlib.sha256(cs).hexdigest(),route.SOURCE_HASH)
        ps=(route.HELPER/'UUIsolation.psm1').read_text()
        self.assertIn(route.SOURCE_HASH,ps)
        self.assertLess(ps.index('if(!$Activate)'),ps.index('-Verb RunAs'))
        self.assertIn(b'FromMinutes(3)',cs)
        self.assertNotIn(b'FWP_ACTION_PERMIT',cs)
        self.assertNotIn('0.6.0',ps)

    def test_no_implicit_peer_or_admin(self):
        args=self.args()
        self.assertFalse(args.activate or args.peer or args.device)
        for flags in [('--peer',),('--activate',),('--device','lab'),('--peer','--device','lab')]:
            with patch('bridge.cli_path') as cli,self.assertRaises(ValueError):
                route.run(self.args(*flags),{})
            cli.assert_not_called()

    def check_run(self,flags=(),ready=b'CHECKED\n',reply=b'',expected_error=False,post='initial'):
        report={}
        with patch('route_check.ctypes.sizeof',return_value=8), \
             patch('bridge.cli_path',return_value=r'C:\bin\uuyc-cli.exe'), \
             patch('bridge.exclusive',nullcontext), \
             patch('route_check.direct.read',return_value={'mixed-port':1080,'mode':'global'}), \
             patch('route_check.configuration',side_effect=['initial',post]), \
             patch('route_check.subprocess.Popen') as popen,patch('route_check.time.sleep'), \
             patch('bridge.devices',return_value=[dict(id='abc',name='lab',online=True,platform='Windows')]) as devices, \
             patch('route_check.Monitor') as monitor,patch('route_check.peer_status') as peer:
            proc=popen.return_value.__enter__.return_value
            proc.stdout.readline.return_value=ready
            proc.communicate.return_value=(reply,b'')
            proc.returncode=0
            with (self.assertRaises(ValueError) if expected_error else nullcontext()):
                route.run(self.args(*flags),report)
            if not flags:
                devices.assert_not_called()
                self.assertNotIn('-Activate',popen.call_args.args[0])
                monitor.assert_not_called()
            if '--peer' not in flags:peer.assert_not_called()
            else:peer.assert_called_once()
            return report

    def test_default_is_preflight_only(self):
        report=self.check_run()
        self.assertEqual(report['stage'],'checked')
        self.assertFalse(report['activated'])
        self.assertTrue(report['settings_unchanged'])

    def test_activation_canceled(self):
        report=self.check_run(('--activate','--device','lab'),b'',expected_error=True)
        self.assertFalse(report['activated'])

    def test_local_release(self):
        report=self.check_run(('--activate','--device','lab'),b'ACTIVE 1234\n',b'CLOSED\n')
        self.assertTrue(report['filter_closed'])

    def test_explicit_peer(self):
        report=self.check_run(('--activate','--device','lab','--peer'),b'ACTIVE 1234\n',b'CLOSED\n')
        self.assertTrue(report['filter_closed'])

    def test_release_unconfirmed(self):
        report=self.check_run(('--activate','--device','lab'),b'ACTIVE 1234\n',expected_error=True)
        self.assertFalse(report['filter_closed'])

    def test_configuration_change(self):
        report=self.check_run(expected_error=True,post='changed')
        self.assertFalse(report['settings_unchanged'])

    def test_longer_timeout_for_session_readback_only(self):
        with patch('bridge.subprocess.run') as cmd:
            cmd.return_value.returncode=0
            cmd.return_value.stdout=b'{"data":{"items":[]},"success":true}'
            self.assertFalse(bridge.terminal_present('cli','test','scratch'))
            self.assertEqual(cmd.call_args.kwargs['timeout'],65)
            bridge.query('cli','status')
            self.assertEqual(cmd.call_args.kwargs['timeout'],30)
