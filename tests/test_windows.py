"""Offline Windows integration tests. No UU login or network is used."""
import json, os, queue, shutil, sys, tempfile, threading, unittest, uuid
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import bridge
import terminal
import direct

@unittest.skipUnless(os.name=='nt','Windows only')
class WindowsTests(unittest.TestCase):
    def test_retry_is_limited_to_handshake(self):
        from contextlib import ExitStack
        from unittest.mock import MagicMock
        for failure in (EOFError,TimeoutError):
            with patch('bridge.Remote') as remote,patch('bridge.time.sleep'),ExitStack() as stack:
                first,second=MagicMock(),MagicMock()
                first.__enter__.side_effect=failure()
                remote.side_effect=[first,second]
                report={}
                dev=dict(name='lab',id='testA',online=True,platform='Windows')
                stack.enter_context(patch('bridge.devices',return_value=[dev]))
                stack.enter_context(patch('bridge.terminal_present',return_value=False))
                result=bridge._connect(stack,'cli',dev,'a'*32,MagicMock(),report)
                self.assertIs(result,second.__enter__.return_value)
                self.assertEqual(report['connection_attempts'],2)
                self.assertNotEqual(remote.call_args_list[0],remote.call_args_list[1])

    def test_guard_failure_blocks_connection(self):
        from contextlib import ExitStack
        from unittest.mock import MagicMock
        with patch('bridge.Remote') as remote,ExitStack() as stack:
            guard=MagicMock()
            guard.ensure.side_effect=RuntimeError('blocked')
            with self.assertRaisesRegex(RuntimeError,'blocked'):
                bridge._connect(stack,'cli','device','a'*32,guard,{})
            remote.assert_not_called()

    def test_default_opens_native_panel(self):
        for action in ('push','pull'):
            base=[action,'--device','lab','--source',r'C:\src','--dest',r'D:\dest']
            for mode,want in [([],True),(['--native-background'],True),(['--terminal'],False)]:
                self.assertEqual(bridge.parser().parse_args(base+mode).native_background,want)

    def test_restore_preserves_fresh_and_reused_panels(self):
        from contextlib import ExitStack, nullcontext
        from unittest.mock import MagicMock
        dev=dict(id='example',name='lab',online=True,platform='Windows')
        for action,kind,preserve in [('push','opened',True),('pull','bound',True),('push','opened',False)]:
            argv=[action,'--device','lab','--source',r'C:\src','--dest',r'D:\dest']
            args=bridge.parser().parse_args(argv+(['--restore-panel'] if preserve else []))
            report={'terminal_release':'closed'}
            guard=MagicMock(report={},count=1,error=None)
            def panel(shell,name,guard,authorize,report,timeout,**task):
                authorize()
                self.assertEqual(task['preserve'],preserve)
                self.assertEqual(task['restorePanel'],preserve)
                self.assertEqual(task['panelHandle'],123 if kind=='bound' else None)
                report.update(panel={'panelAction':kind},panel_release='preserved' if preserve else 'closed')
            with ExitStack() as stack:
                stack.enter_context(patch('bridge.devices',return_value=[dev]))
                stack.enter_context(patch('bridge._connect'))
                stack.enter_context(patch('bridge.exclusive',return_value=nullcontext()))
                stack.enter_context(patch('bridge.transfer',side_effect=lambda d,s,t,r,send,record:send()))
                held=stack.enter_context(patch('background.hold_existing',return_value=nullcontext(123 if kind=='bound' else None)))
                live=stack.enter_context(patch('background.send',side_effect=panel))
                report['cleanup_errors']=[]
                bridge._dispatch(args,report,'cli',guard)
                live.assert_called_once()
                self.assertEqual(held.call_count,int(preserve))
                self.assertTrue(report['disconnected'])

    def test_session_panel_guard(self):
        import background
        for status,answer,want in [(b'NONE',b'',None),(b'HELD 123',b'EVENTS 0',123)]:
            report={}
            with patch('background.subprocess.Popen') as popen:
                proc=popen.return_value.__enter__.return_value
                proc.stdout.readline.return_value=status
                proc.returncode=0
                proc.communicate.return_value=(answer,b'')
                with background.hold_existing('shell','lab',report) as handle:
                    self.assertEqual(handle,want)
                    if want:self.assertEqual(report['panel_guard'],'held')
                if want:
                    self.assertEqual(report['panel_guard'],'released')
                    self.assertEqual(report['session_panel_activations'],0)
                else:self.assertEqual(report,{})

    def test_guard_releases_on_preparation_timeout(self):
        import background
        report={}
        with patch('background.subprocess.Popen') as popen:
            proc=popen.return_value.__enter__.return_value
            proc.stdout.readline.return_value=b'HELD 123'
            proc.returncode=0
            proc.communicate.return_value=(b'EVENTS 0',b'')
            with self.assertRaises(TimeoutError):
                with background.hold_existing('shell','lab',report):
                    raise TimeoutError('Cached UU receipt unavailable')
            self.assertEqual(report['panel_guard'],'released')
            self.assertEqual(report['session_panel_activations'],0)

    def test_session_panel_activation_reported(self):
        import background
        report={}
        with patch('background.subprocess.Popen') as popen:
            proc=popen.return_value.__enter__.return_value
            proc.stdout.readline.return_value=b'HELD 123'
            proc.returncode=0
            proc.communicate.return_value=(b'EVENTS 1',b'')
            with self.assertRaisesRegex(RuntimeError,'activated'):
                with background.hold_existing('shell','lab',report):pass
            self.assertEqual(report['session_panel_activations'],1)

    def test_transports_are_separate(self):
        import inspect
        source=inspect.getsource(bridge._dispatch)
        self.assertIn('wire(peer,guard',source)
        self.assertNotIn('native(',source)
        self.assertNotIn('SetCursorPos',source)
        self.assertIn('if fast:',source)
        self.assertIn('background.send(',source)

    def test_panel_no_desktop_input(self):
        import re
        scripts=sorted(bridge.HERE.rglob('*.psm1'))+[bridge.HERE/'PanelGuard.cs']
        self.assertGreaterEqual(len(scripts),4)
        for path in scripts:
            source=path.read_text(encoding='utf-8-sig')
            if path.name=='PanelGuard.cs':
                # Only the explicit minimized-panel restore can display a window.
                self.assertIn('const int ShowNoActivate=4;',source)
                self.assertIn('if(!pinned || !Protects(h) || !IsIconic(h)',source)
                self.assertEqual(source.count('ShowWindow(h,ShowNoActivate);'),1)
                source=source.replace('extern bool ShowWindow(IntPtr h,int mode);','')
                source=source.replace('ShowWindow(h,ShowNoActivate);','')
            self.assertNotRegex(source,re.compile(r'SetCursorPos|mouse_event|keybd_event|SendInput|SetForegroundWindow|SetFocus|AttachThreadInput|ShowWindow|Clipboard|SendKeys|SwitchToThisWindow|SetActiveWindow|\.SetValue\(',re.I))
            self.assertNotRegex(source,r'(?i)\b[A-Z]{2,12}-\d{8}[A-Z]{3,8}\b')

    def test_panel_waits_for_stable_background(self):
        import subprocess
        script=r"""
$ErrorActionPreference='Stop'
& (Import-Module $env:OPEN_SCRIPT -PassThru) {
class Quiet {
 static [int]$AppHits=0
 static [int]$ticks=0
 static [int]$until=7
 static [IntPtr]GetForegroundWindow(){
  if([Quiet]::ticks -le [Quiet]::until){return [IntPtr]15}
  return [IntPtr]29
 }
}
function Start-Sleep($Milliseconds){[Quiet]::ticks++}
$panel=@{Current=@{ProcessId=42;NativeWindowHandle=15}}
function Find-Panel { $panel }
$bound=Wait-IdleFilePanel $panel ([IntPtr]15) 42
if([Quiet]::ticks -ne 19 -or $bound.Current.NativeWindowHandle -ne 15){throw 'did not wait'}
foreach($case in 'foreground','other','taken'){
 [Quiet]::ticks=0
 [Quiet]::until=if($case -eq 'foreground'){100}else{0}
 if($case -eq 'other'){function Find-Panel { @{Current=@{ProcessId=42;NativeWindowHandle=16}} }}
 if($case -eq 'taken'){[Quiet]::AppHits=1}
 $stopped=$false
 try{Wait-IdleFilePanel $panel ([IntPtr]15) 42}catch{if($_.Exception.Message -notlike 'UU *'){throw};$stopped=$true}
 if(!$stopped){throw "accepted $case"}
}
}
"""
        subprocess.run([shutil.which('pwsh.exe') or 'powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                       env=dict(os.environ,OPEN_SCRIPT=str(bridge.HERE/'UUFilePanel.psm1')),
                       check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)

    def test_preserve_unrelated_queue(self):
        import subprocess
        script=r"""
$ErrorActionPreference='Stop'
& (Import-Module $env:QUEUE_SCRIPT -PassThru) {
$id='a'*32
$file='uuf-'+$id+'.zip'
$grid=[pscustomobject]@{Current=@{RowCount=0}; cells=@($file,'4','',("C:\Temp\uuf-out-$id\"+$file),"D:\Temp\uuf-in-$id")}
$grid|Add-Member ScriptMethod GetItem {param($r,$c) @{Current=@{Name=$this.cells[$c]}}}
if(!(Confirm-BridgeQueue $grid)){throw 'empty'}
$grid.Current.RowCount=1
if(!(Confirm-BridgeQueue $grid)){throw 'completed'}
foreach($column in 0,1,3,4){
 $old=$grid.cells[$column]
 $grid.cells[$column]='other'
 if(Confirm-BridgeQueue $grid){throw "accepted wrong column $column"}
 $grid.cells[$column]=$old
}
}
"""
        subprocess.run([shutil.which('pwsh.exe') or 'powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                       env=dict(os.environ,QUEUE_SCRIPT=str(bridge.HERE/'UUFilePanel.psm1')),
                       check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)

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
            import stream
            from types import SimpleNamespace
            for action in ['push','pull']:
                receive=dest/('resume-'+action)
                receive.mkdir()
                args=SimpleNamespace(command=action,source=str(src),dest=str(receive),timeout=90)
                report={}
                stream.run(args,peer,lambda:None,report)
                self.assertTrue(report['receipt']['verified'])
                self.assertEqual((receive/src.name/'样本.dat').read_bytes(),(src/'样本.dat').read_bytes())
                self.assertTrue((receive/src.name/'空目录').is_dir())
                self.assertTrue((dest2/src.name/'空目录').is_dir())
                self.assertEqual((dest2/src.name/'样本.dat').read_bytes(),(src/'样本.dat').read_bytes())
