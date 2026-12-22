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
    def test_default_uses_terminal(self):
        import inspect
        source=inspect.getsource(bridge.run)
        self.assertIn('wire(peer,guard',source)
        self.assertNotIn('native(',source)
        self.assertNotIn('SetCursorPos',source)
        self.assertIn('if fast:',source)
        self.assertIn('background.send(',source)

    def test_panel_no_desktop_input(self):
        import re
        scripts=sorted(bridge.HERE.glob('*.ps1'))
        self.assertGreaterEqual(len(scripts),4)
        for path in scripts:
            source=path.read_text(encoding='utf-8-sig')
            self.assertNotRegex(source,re.compile(r'SetCursorPos|mouse_event|keybd_event|SendInput|SetForegroundWindow|SetFocus|AttachThreadInput|ShowWindow|Clipboard|SendKeys|SwitchToThisWindow|SetActiveWindow|\.SetValue\(',re.I))
            self.assertNotIn('SAMPLE-TEST-HOST',source)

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
            def queue_copy(**options):
                import wire
                return wire.wire(peer,direct.DirectGuard(),90,**options)
            for direction in ['push','pull']:
                record={'job':uuid.uuid4().hex}
                dest2=dest/direction
                dest2.mkdir()
                bridge.transfer(direction,str(src),str(dest2),peer.call,queue_copy,record)
                self.assertEqual(record['stage'],'verified')
                self.assertEqual(record['cleanup_errors'],[])
                self.assertTrue((dest2/src.name/'空目录').is_dir())
                self.assertEqual((dest2/src.name/'样本.dat').read_bytes(),(src/'样本.dat').read_bytes())
