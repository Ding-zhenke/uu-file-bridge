"""Offline Windows integration tests. No UU login or network is used."""
import json, os, queue, shutil, sys, tempfile, threading, unittest, uuid
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/uu-transfer/scripts'))
import bridge
import terminal
import direct

@unittest.skipUnless(os.name=='nt','Windows only')
class WindowsTests(unittest.TestCase):
    def test_panel_handshake(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(bridge,'HERE',Path(tmp)):
            task={'job':uuid.uuid4().hex,'timeout':10}
            script=Path(tmp)/'native.ps1'
            script.write_text("""$cfg=$env:UU_BRIDGE_TASK|ConvertFrom-Json
[Console]::WriteLine('READY '+$cfg.job)
if([Console]::ReadLine() -cne 'SEND'){throw 'send missing'}
[pscustomobject]@{job=$cfg.job;state='4';seconds=.1}|ConvertTo-Json -Compress
""",encoding='utf-8-sig')
            with patch('direct.audit',return_value={}):
                self.assertEqual(bridge.native(task,direct.DirectGuard())['job'],task['job'])
            with patch('direct.audit',side_effect=RuntimeError('proxy')):
                with self.assertRaisesRegex(RuntimeError,'proxy'):
                    bridge.native(task,direct.DirectGuard())

    def test_real_powershell_frames(self):
        import socket
        with socket.socket() as server:
            try:
                server.bind(('127.0.0.1',0))
                server.listen(1)
                with socket.create_connection(server.getsockname(),timeout=2):
                    server.accept()[0].close()
            except OSError:
                self.skipTest('pywinpty requires local loopback sockets')
        from winpty import PtyProcess
        class Local(terminal.Remote):
            def __init__(self):
                self.p=PtyProcess.spawn([shutil.which('powershell.exe'),'-NoProfile','-NoLogo'],dimensions=(32,180))
                self.q=queue.Queue()
                self.cache=''
                threading.Thread(target=self.reader,daemon=True).start()
            def ready(self):
                self.wait(r'PS\s*[A-Z]:\\[^\r\n>]*>',20)
            def close(self):
                self.p.close(force=True)
        with tempfile.TemporaryDirectory() as tmp,Local() as peer:
            src=Path(tmp)/"中文 测试 ' & $a"
            src.mkdir()
            (src/'空目录').mkdir()
            (src/'样本.dat').write_bytes(os.urandom(8192))
            dest=Path(tmp)/'receive'
            dest.mkdir()
            def queue_copy(source,receive,direction,job):
                shutil.copyfile(next(Path(source).iterdir()),Path(receive)/('uuf-'+job+'.zip'))
                return dict(job=job,state='4',seconds=.1)
            for direction in ['push','pull']:
                record={'job':uuid.uuid4().hex}
                dest2=dest/direction
                dest2.mkdir()
                bridge.transfer(direction,str(src),str(dest2),peer.call,queue_copy,record)
                self.assertEqual(record['stage'],'verified')
                self.assertEqual(record['cleanup_errors'],[])
                self.assertTrue((dest2/src.name/'空目录').is_dir())
                self.assertEqual((dest2/src.name/'样本.dat').read_bytes(),(src/'样本.dat').read_bytes())
