"""Exercise the real WinEvent guard against hidden test windows only."""
import ctypes as c
import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest
import uuid


@unittest.skipUnless(os.name=='nt','Win32 only')
class PanelGuardTests(unittest.TestCase):
    def test_hidden_owned_window(self):
        self._run_guard('File Transfer')

    def test_device_caption_before_show(self):
        self._run_guard('Example Workstation')

    def _run_guard(self,caption):
        u=c.WinDLL('user32',use_last_error=True)
        if not u.GetForegroundWindow():self.skipTest('No interactive desktop')
        k=c.WinDLL('kernel32',use_last_error=True)
        ptr=c.c_void_p
        class Class(c.Structure):
            _fields_=[('style',c.c_uint),('proc',ptr),('extra',c.c_int),('wnd',c.c_int),
                      ('instance',ptr),('icon',ptr),('cursor',ptr),('brush',ptr),
                      ('menu',c.c_wchar_p),('name',c.c_wchar_p)]
        k.GetModuleHandleW.restype=ptr
        instance=ptr(k.GetModuleHandleW(None))
        name='QtFixtureQWindow'+uuid.uuid4().hex
        cls=Class(proc=c.cast(u.DefWindowProcW,ptr),instance=instance,name=name)
        self.assertTrue(u.RegisterClassW(c.byref(cls)))
        self.addCleanup(u.UnregisterClassW,name,instance)
        u.CreateWindowExW.restype=ptr
        def make(title):
            h=ptr(u.CreateWindowExW(0,name,title,0,0,0,1,1,None,None,instance,None))
            self.assertTrue(h)
            self.addCleanup(u.DestroyWindow,h)
            self.assertFalse(u.IsWindowVisible(h))
            return h
        home=make('home')
        video=make('Example Workstation')
        old=make('File Transfer')
        path=Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts/PanelGuard.cs'
        script=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -Path $env:TEST_GUARD
$g=[PanelGuard]::new([IntPtr][long]$env:TEST_HOME,[uint32]$env:TEST_PID,'File Transfer')
try {
 $g.Arm('Example Workstation')
 $event=$g.GetType().GetMethod('OnEvent',[Reflection.BindingFlags]'NonPublic,Instance')
 $video=[IntPtr][long]$env:TEST_VIDEO
 $event.Invoke($g,@([IntPtr]::Zero,[uint32]3,$video,[int]0,[int]0,[uint32]0,[uint32]0))
 if(!$g.WasForeground($video) -or !$g.Healthy -or $g.Activations){throw 'Unrelated remote-control window blocked transfer'}
 [Console]::WriteLine('ARMED')
 $target=[IntPtr][long][Console]::ReadLine()
 for($i=0;$i -lt 150 -and !$g.Protects($target);$i++){Start-Sleep -Milliseconds 20}
 if(!$g.Protects($target) -or !$g.BeforeVisible -or $g.Activations){throw 'No pre-show protection'}
 $event.Invoke($g,@([IntPtr]::Zero,[uint32]3,$video,[int]0,[int]0,[uint32]0,[uint32]0))
 if(!$g.Protects($target)){throw 'Remote video changed the file panel guard'}
 $event.Invoke($g,@([IntPtr]::Zero,[uint32]3,$target,[int]0,[int]0,[uint32]0,[uint32]0))
 if(!$g.WasForeground($target) -or $g.Healthy -or !$g.Activations){throw 'Panel foreground was missed'}
 [Console]::WriteLine('GUARDED')
 [void][Console]::ReadLine()
}finally{$g.Dispose()}
"""
        with subprocess.Popen([shutil.which('pwsh.exe') or 'powershell.exe','-NonInteractive','-NoProfile','-Command',script],
                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',
                 creationflags=subprocess.CREATE_NO_WINDOW,
                 env=dict(os.environ,TEST_HOME=str(home.value),TEST_VIDEO=str(video.value),TEST_PID=str(os.getpid()),TEST_GUARD=str(path))) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(),'ARMED')
                other=make('other')
                new=make(caption)
                proc.stdin.write(str(new.value)+'\n')
                proc.stdin.flush()
                deadline=time.monotonic()+5
                def protected(h):return bool(u.GetWindowLongW(h,-20)&0x08000000)
                msg=c.create_string_buffer(64)
                def pump():
                    while u.PeekMessageW(msg,None,0,0,1):u.DispatchMessageW(msg)
                    time.sleep(.002)
                while time.monotonic()<deadline and not protected(new):pump()
                self.assertTrue(protected(new),'No WS_EX_NOACTIVATE on the new window')
                self.assertFalse(protected(home) or protected(video) or protected(other) or protected(old))
                proc.stdin.write('\n')
                proc.stdin.flush()
                while time.monotonic()<deadline and proc.poll() is None:pump()
                out=proc.communicate(timeout=7)[0]
                self.assertIn('GUARDED',out)
                self.assertEqual(proc.returncode,0,out)
                self.assertFalse(protected(new))
            finally:
                if proc.poll() is None:proc.kill()
