"""Proxy gates, using synthetic data only."""
import contextlib, io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as Row
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import bridge, direct, wire


class RouteTests(unittest.TestCase):
    def test_no_logging_override(self):
        for name in ('doctor','devices','plan','push','pull'):
            args=[name]
            if name in ('plan','push','pull'):args+=['--device','test']
            if name in ('push','pull'):args+=['--source','S','--dest','D']
            bridge.parser().parse_args(args)
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                bridge.parser().parse_args(['--allow-'+'uu-logs']+args)

    def test_any_enabled_proxy_blocks(self):
        direct.require_clean(False,False,False,False)
        for i in range(4):
            flags=[False]*4
            flags[i]=True
            with self.assertRaises(RuntimeError):direct.require_clean(*flags)

    def test_read_only_winhttp_checks(self):
        with patch.dict(os.environ,SystemRoot='Windows'),patch.object(direct.subprocess,'CREATE_NO_WINDOW',0,create=True), \
             patch.object(direct.subprocess,'run') as run:
            flags=dict(ProxyIsEnabled=False,AutoConfigIsEnabled=False,AutoDetect=False)
            run.return_value=Row(returncode=0,stdout=b'header\n'+json.dumps(flags).encode())
            direct.advanced_check()
            self.assertEqual(run.call_args.args[0][-3:],['winhttp','show','advproxy'])
            for k in flags:
                run.return_value.stdout=json.dumps(dict(flags,**{k:True})).encode()
                with self.assertRaises(RuntimeError):direct.advanced_check()
            run.return_value.stdout=b'unknown'
            with self.assertRaises(RuntimeError):direct.advanced_check()

    def test_both_log_domains_blocked(self):
        for host in direct.REPORT_HOSTS:
            with patch('direct.read',side_effect=[{'tun':{'enable':False}},
                 {'connections':[{'metadata':dict(host=host+'.',destinationPort=443)}]}]):
                with self.assertRaises(RuntimeError):direct.check_mihomo()

    def test_tunnel_and_unreadable_state(self):
        for cfg in ({},{'tun':{'enable':True}},{'tun':{'enable':False},'redir-port':123}):
            with patch('direct.read',return_value=cfg):
                with self.assertRaises(RuntimeError):direct.check_mihomo()

    def test_local_proxy_socket(self):
        for ip in ('127.10.0.1','::1','::ffff:127.0.0.1'):
            row=Row(pid=1,raddr=Row(ip=ip,port=9012))
            listener=Row(pid=2,laddr=Row(port=9012),status='LISTEN')
            with self.assertRaises(RuntimeError):direct.inspect_tcp([row,listener],{1},{2},set())

    def test_unknown_proxy_client_and_tunnel(self):
        app=Row(pid=1,info=dict(name='GameViewer.exe'))
        proxy=Row(pid=2,info=dict(name='sing-box.exe'))
        with patch.dict(os.environ,{},clear=True),patch('direct.system_check'), \
             patch('psutil.net_if_stats',return_value={}) as stats,patch('psutil.process_iter',return_value=[app,proxy]) as procs:
            with self.assertRaisesRegex(RuntimeError,'unverified'):direct.audit()
            stats.return_value={'Wintun':Row(isup=True)}
            procs.return_value=[app]
            with self.assertRaisesRegex(RuntimeError,'tunnel'):direct.audit()

    def test_strict_clean_route(self):
        app=Row(pid=1,info=dict(name='GameViewer.exe'))
        with patch.dict(os.environ,{},clear=True),patch('direct.system_check'),patch('direct.advanced_check'), \
             patch('psutil.net_if_stats',return_value={}),patch('psutil.process_iter',return_value=[app]), \
             patch('psutil.net_connections',return_value=[]),patch('bridge.cli_path',return_value='cli'),patch('bridge.devices',return_value=[]):
            report={}
            bridge.run(bridge.parser().parse_args(['devices']),report)
            self.assertFalse(report['route']['alert'])
            self.assertEqual(report['route']['policy'],'direct-only')

    def test_mandatory_peer_monitor(self):
        for state in ('blocked','0','bad','5'):
            report={}
            with patch('wire.frame',side_effect=['started',state,'closed']):
                with (contextlib.nullcontext() if state=='5' else self.assertRaises(ValueError)):
                    with wire.peer_watch(None,'a'*32,report,60):pass
            self.assertTrue(report['peer_monitor_closed'])
            self.assertEqual('peer_route' in report,state=='5')

    def test_peer_alert_sticky(self):
        with tempfile.TemporaryDirectory() as tmp,patch('direct.audit',side_effect=RuntimeError('blocked')):
            direct.watch(Path(tmp),30)
            self.assertTrue(json.loads((Path(tmp)/'watch.json').read_text())[1])
            self.assertTrue((Path(tmp)/'stopped').exists())

    def test_no_data_if_peer_denies(self):
        dev=dict(name='lab',id='test',online=True,platform='Windows')
        args=bridge.parser().parse_args(['pull','--device','lab','--source','src','--dest','dst','--check-peer'])
        with patch('bridge.exclusive',contextlib.nullcontext),patch('bridge.devices',return_value=[dev]), \
             patch('bridge._connect'),patch('wire.frame',side_effect=['started','blocked','closed']),patch('bridge.transfer') as transfer:
            with self.assertRaisesRegex(ValueError,'direct-only'):bridge._dispatch(args,{},'cli',MagicMock())
            transfer.assert_not_called()
