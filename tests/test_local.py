"""Offline tests, no desktop client, elevation or remote session."""
import contextlib, os, queue, shutil, subprocess, sys, tempfile, threading, unittest, uuid
from pathlib import Path
from types import SimpleNamespace as Row
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/uu-transfer/scripts'))
import bridge, direct, terminal


class LocalTests(unittest.TestCase):
    def test_environment_only_covered_loopback(self):
        endpoints={'127.0.0.1:1080'}
        for value in ('http://127.0.0.1:1080','socks5://127.0.0.1:1080/'):
            self.assertTrue(direct.protected_endpoint(value,endpoints))
            self.assertFalse(direct.protected_endpoint(value,()))
        for value in ('http://127.0.0.1:1081','http://127.0.0.1:1080@example.org','http://example.org:1080'):
            self.assertFalse(direct.protected_endpoint(value,endpoints))

    def test_no_peer_monitor(self):
        for mode in ('push','pull'):
            args=bridge.parser().parse_args([mode,'--device','lab','--source','src','--dest','dst'])
            self.assertFalse(args.check_peer)
            dev=dict(name='lab',id='test',online=True,platform='Windows')
            report={}
            def transfer(*args):
                report.update(terminal_release='closed',panel_release='closed',cleanup_errors=[])
            with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,LOCALAPPDATA=tmp), \
                 patch('bridge.exclusive',contextlib.nullcontext),patch('bridge.devices',return_value=[dev]), \
                 patch('bridge._connect'),patch('bridge.transfer',transfer),patch('wire.peer_watch') as watch:
                bridge._dispatch(args,report,'cli',MagicMock())
                watch.assert_not_called()
                self.assertTrue(report['disconnected'])

    def test_no_elevation(self):
        for active in (False,True):
            guard=MagicMock(count=1,report={'local_wfp':True},error=None)
            with patch.dict(os.environ),patch('direct.system_check',side_effect=direct.ManualProxy()), \
                 patch('route_check.prepare',return_value=(['shell'],{},'cli',{1080},'same','global')), \
                 patch('route_check.subprocess.Popen') as proc,patch('route_check.configuration',return_value='same'), \
                 patch('route_check.Monitor',return_value=guard),patch('direct.audit'), \
                 patch('bridge.devices',return_value=[]) as query,patch('route_check.manage') as setup:
                child=proc.return_value.__enter__.return_value
                child.stdout.readline.return_value=b'ACTIVE 1' if active else b''
                child.communicate.return_value=(b'CLOSED',b'')
                child.returncode=0
                report={}
                with (contextlib.nullcontext() if active else self.assertRaisesRegex(ValueError,'local-policy')):
                    bridge.run(bridge.parser().parse_args(['devices']),report)
                self.assertEqual(proc.call_args.args[0],['shell','-Policy','Verify'])
                setup.assert_not_called()
                self.assertEqual(query.call_count,int(active))
                if active:self.assertTrue(report['local_isolation']['verifier_closed'])

    def test_win10(self):
        def response(b):return Row(stdout=b,returncode=0)
        with patch.dict(os.environ,SystemRoot='Windows'),patch.object(sys,'getwindowsversion',create=True,
                return_value=Row(major=10,build=19045,product_type=1)),patch('direct.system_check') as api, \
                patch('direct.legacy_settings') as registry,patch.object(subprocess,'CREATE_NO_WINDOW',0,create=True), \
                patch('direct.subprocess.run') as run:
            for data in (b'Direct access (no proxy server).','直接访问(没有代理服务器)'.encode('gbk')):
                run.side_effect=list(map(response,[b'unknown command',b'show proxy',data]))
                self.assertEqual(direct.advanced_check(),'native-win10')
            self.assertEqual(registry.call_count,2)
            self.assertEqual(api.call_count,2)
            for seq in ([b'{}'],[b'unknown',b'show advproxy'],[b'unknown',b'proxy',b'Proxy Server']):
                run.side_effect=list(map(response,seq))
                with self.assertRaises(RuntimeError):direct.advanced_check()

    def test_fold(self):
        peer=terminal.Remote.__new__(terminal.Remote)
        peer.cache='Ra!abc\r\n\x1b[32m123;'
        self.assertEqual(peer.wait(r'Ra!(\w+);',0,compact=True)[1],'abc123')

    @unittest.skipUnless(os.name=='nt','Windows PowerShell')
    def test_local_pipes_and_lost_pack(self):
        class Pipe(terminal.Remote):
            def __init__(self):
                self.p=subprocess.Popen(['powershell.exe','-NoLogo','-NonInteractive','-NoProfile','-Command','-'],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                self.q=queue.Queue()
                self.cache=''
                self.commands=[]
                threading.Thread(target=self.reader,daemon=True).start()
            def ready(self):self.runtime()
            def reader(self):
                while True:
                    data=self.p.stdout.read1(4096)
                    if not data:break
                    self.q.put(data.decode('ascii','replace'))
                self.q.put(None)
            def line(self,s):
                self.commands.append(s)
                self.p.stdin.write((s+'\n').encode('ascii'))
                self.p.stdin.flush()
            def wait(self,pat,timeout=30,**kw):
                if pat.startswith('A') and getattr(self,'drop',0)>0:
                    self.drop-=1
                    raise TimeoutError
                if pat.startswith('DONE') or ('Substring(48,48)' in self.commands[-1] and getattr(self,'lost',0)<2):
                    if not pat.startswith('DONE'):self.lost=getattr(self,'lost',0)+1
                    raise TimeoutError
                return super().wait(pat,min(timeout,10),**kw)
            def close(self):
                self.p.stdin.close()
                self.p.wait(timeout=10)
                self.p.stdout.close()
        with tempfile.TemporaryDirectory() as tmp,Pipe() as peer:
            src=Path(tmp)/'test.txt'
            src.write_text('sample')
            job=uuid.uuid4().hex
            result=peer.call('pack',job,source=str(src))
            self.assertEqual(sum('$ufreply=' in s for s in peer.commands),1)
            self.assertEqual(peer.lost,2)
            self.assertTrue(any('Substring(48,16)' in line for line in peer.commands))
            self.assertTrue(peer.call('clean',job,role='out',sha=result['sha']))
            job=uuid.uuid4().hex
            with patch.object(peer,'receipt',side_effect=TimeoutError),self.assertRaises(TimeoutError):
                peer.call('pack',job,source=str(src))
            self.assertFalse((Path(tempfile.gettempdir())/('uuf-out-'+job)).exists())
            self.assertEqual(src.read_text(),'sample')
            def copy(source,receive,job,**kw):
                name='uuf-'+job+'.zip'
                shutil.copyfile(Path(source)/name,Path(receive)/name)
                return {'job':job,'state':'4','seconds':.1}
            for lost in (0,1,3):
                dest=Path(tmp)/str(lost)
                dest.mkdir()
                peer.drop=lost
                report={'job':uuid.uuid4().hex}
                send=MagicMock(side_effect=copy)
                bridge.transfer('push',str(src),str(dest),peer.call,send,report)
                send.assert_called_once()
                self.assertEqual(report['stage'],'verified')
                self.assertEqual(report['receipt'].get('recovered',False),lost==3)
                self.assertEqual(report['cleanup_errors'],[])
                self.assertEqual((dest/src.name).read_bytes(),src.read_bytes())
