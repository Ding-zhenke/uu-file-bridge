// External, per-UU-thread window events. No input hooks or code inside the UU process.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public sealed class PanelGuard : IDisposable {
    const int ExStyle=-20, NoActivate=0x08000000;
    const uint Foreground=3, Create=0x8000, Destroy=0x8001, Show=0x8002, Name=0x800c;
    const uint Quit=0x12, NoActivateBottom=0x0001|0x0002|0x0010|0x0200|0x4000;
    delegate void Notify(IntPtr hook,uint ev,IntPtr h,int obj,int child,uint tid,uint stamp);
    delegate bool Each(IntPtr h,IntPtr param);
    [DllImport("user32.dll")] static extern IntPtr SetWinEventHook(uint low,uint high,IntPtr mod,Notify cb,uint pid,uint thread,uint flags);
    [DllImport("user32.dll")] static extern bool UnhookWinEvent(IntPtr hook);
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint tid,Each cb,IntPtr data);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h,uint flag);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowTextW(IntPtr h,StringBuilder text,int n);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassNameW(IntPtr h,StringBuilder text,int n);
    [DllImport("user32.dll")] static extern int GetWindowLongW(IntPtr h,int key);
    [DllImport("user32.dll")] static extern int SetWindowLongW(IntPtr h,int key,int value);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool PeekMessageW(IntPtr m,IntPtr h,uint low,uint high,uint remove);
    [DllImport("user32.dll")] static extern int GetMessageW(IntPtr m,IntPtr h,uint low,uint high);
    [DllImport("user32.dll")] static extern bool PostThreadMessageW(uint id,uint code,IntPtr w,IntPtr l);
    readonly uint owner,ui;
    readonly IntPtr homeWindow;
    readonly bool pinned;
    readonly Thread thread;
    readonly HashSet<IntPtr> existing=new HashSet<IntPtr>();
    readonly Dictionary<IntPtr,int> wasForeground=new Dictionary<IntPtr,int>();
    IntPtr verified;
    readonly ManualResetEvent ready=new ManualResetEvent(false);
    readonly Notify callback;
    readonly string title;
    string deviceTitle;
    IntPtr newCandidate;
    volatile uint worker;
    volatile bool failed,armed,stop,prepared;
    IntPtr attached;
    bool changed;
    int hits,early;
    public int Activations { get { return Volatile.Read(ref hits); } }
    public bool BeforeVisible { get { return Volatile.Read(ref early)!=0; } }
    public bool Healthy { get { return !failed && thread.IsAlive && Activations==0; } }
    public PanelGuard(IntPtr home,uint pid,string label):this(home,pid,label,false){}
    public PanelGuard(IntPtr home,uint pid,string label,bool bind){
        uint who;
        ui=GetWindowThreadProcessId(home,out who);
        if(ui==0 || who!=pid || label.Length==0)throw new InvalidOperationException("Unexpected UU owner");
        owner=pid;title=label;homeWindow=home;pinned=bind;
        callback=OnEvent;
        thread=new Thread(Watch);thread.IsBackground=true;thread.Start();
        if(!ready.WaitOne(2500) || !Healthy){Dispose();throw new InvalidOperationException("Window observer unavailable");}
    }
    static bool Active(IntPtr h){
        return GetForegroundWindow()==h && !IsIconic(h);
    }
    public void Arm(){Arm(null);}
    public void Arm(string device){
        uint who;
        IntPtr front=GetForegroundWindow();
        if(!Healthy || front==IntPtr.Zero || GetWindowThreadProcessId(front,out who)==0 || Active(homeWindow))
            throw new InvalidOperationException("Keep the UU home window in the background");
        deviceTitle=device;
        armed=true;
        if(pinned){
            if(!Match(homeWindow) || !IsWindowVisible(homeWindow))throw new InvalidOperationException("Invalid bound file window");
            OnEvent(IntPtr.Zero,Show,homeWindow,0,0,ui,0);
            if(!Protects(homeWindow))throw new InvalidOperationException("Cannot protect the bound panel");
        }
    }
    bool Match(IntPtr h){
        uint pid;
        if(h==IntPtr.Zero || GetWindowThreadProcessId(h,out pid)!=ui || pid!=owner ||
           GetAncestor(h,2)!=h)return false;
        if(pinned)return h==homeWindow;
        if(existing.Contains(h))return false;
        if(h==Interlocked.CompareExchange(ref verified,IntPtr.Zero,IntPtr.Zero))return true;
        StringBuilder s=new StringBuilder(256);
        GetClassNameW(h,s,256);
        string cls=s.ToString();
        if(!(cls.StartsWith("Qt",StringComparison.Ordinal) && cls.Contains("QWindow")) &&
           !cls.EndsWith("FileTransferMainWindow",StringComparison.Ordinal))return false;
        s.Clear(); GetWindowTextW(h,s,256);
        string text=s.ToString().Trim();
        if(text==title || text=="File Transfer" || text=="UU远程 - "+title)return true;
        // Qt assigns the device caption just before first show. Restrict this
        // early style change to the new top-level window on the home UI thread.
        // UI Automation still verifies the actual file controls before input.
        return !String.IsNullOrEmpty(deviceTitle) && text==deviceTitle &&
            (h==attached || (h==newCandidate && !IsWindowVisible(h)));
    }
    void OnEvent(IntPtr hook,uint ev,IntPtr h,int obj,int child,uint tid,uint stamp){
        try{
            if(ev==Foreground){
                lock(wasForeground){int n;wasForeground.TryGetValue(h,out n);wasForeground[h]=n+1;}
                // UU video sessions share the same process. Only track our own windows.
                if(h!=IntPtr.Zero && (h==attached || (attached==IntPtr.Zero && h==homeWindow) ||
                   (armed && Match(h)))) Interlocked.Increment(ref hits);
                return;
            }
            if(!armed || stop || failed || obj!=0 || child!=0 || tid!=ui)return;
            if(ev==Create && attached==IntPtr.Zero && !pinned && h!=homeWindow &&
               !existing.Contains(h) && GetAncestor(h,2)==h)newCandidate=h;
            if(ev==Destroy){
                if(h==newCandidate)newCandidate=IntPtr.Zero;
                if(h==attached){prepared=false;attached=IntPtr.Zero;changed=false;armed=false;}
                return;
            }
            if((ev!=Create && ev!=Show && ev!=Name) || !Match(h))return;
            if(attached!=IntPtr.Zero && attached!=h){failed=true;return;}
            if(Active(h) || Activations!=0){failed=true;return;}
            if(attached==IntPtr.Zero){
                bool invisible=!IsWindowVisible(h);
                attached=h;
                int style=GetWindowLongW(h,ExStyle);
                if((style&NoActivate)==0){
                    SetWindowLongW(h,ExStyle,style|NoActivate);
                    changed=true;
                }
                if((GetWindowLongW(h,ExStyle)&NoActivate)==0){failed=true;return;}
                if(invisible && !IsWindowVisible(h))Interlocked.Exchange(ref early,1);
                prepared=true;
            }
            if(!pinned && IsWindowVisible(h) && !Bottom(h))failed=true;
        }catch{failed=true;}
    }
    const int ShowNoActivate=4;
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h,int mode);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    public void LowerBoundPanel(){
        IntPtr h=homeWindow;
        if(!pinned || !Protects(h) || !Bottom(h) || !Protects(h))
            throw new InvalidOperationException("Cannot lower the dedicated file panel");
    }
    public void RestoreBoundPanel(){
        IntPtr h=homeWindow;
        if(!pinned || !Protects(h) || !IsIconic(h) || !Bottom(h) || !Protects(h))
            throw new InvalidOperationException("Cannot restore a non-bound file panel");
        ShowWindow(h,ShowNoActivate);
        if(!Protects(h) || !Bottom(h))
            throw new InvalidOperationException("File panel restoration interrupted");
    }
    static bool Bottom(IntPtr h){
        // HWND_BOTTOM, SWP_NOACTIVATE, no resize/move, no owner reordering.
        return SetWindowPos(h,new IntPtr(1),0,0,0,0,NoActivateBottom);
    }
    // Qt may expose the transfer title through UI Automation only. The caller
    // must first verify the file-window class, target label and both file grids.
    public int ForegroundCount(IntPtr h){
        lock(wasForeground){int n;wasForeground.TryGetValue(h,out n);return n;}
    }
    public bool WasForeground(IntPtr h){
        lock(wasForeground)return wasForeground.ContainsKey(h);
    }
    public string Report(IntPtr h){
        uint pid;
        uint tid=GetWindowThreadProcessId(h,out pid);
        lock(wasForeground)
          return String.Format("armed={0} healthy={1} existing={2} thread={3} owner={4} top={5} seen={6} visible={7} attached={8} style={9} early={10}",
              armed,Healthy,existing.Contains(h),tid==ui,pid==owner,GetAncestor(h,2)==h,
              wasForeground.ContainsKey(h),IsWindowVisible(h),h==attached,(GetWindowLongW(h,ExStyle)&NoActivate)!=0,BeforeVisible);
    }
    public bool BindVerifiedPanel(IntPtr h){
        uint pid;
        lock(wasForeground){
            if(!armed || !Healthy || h==IntPtr.Zero || h==homeWindow || existing.Contains(h) ||
               GetWindowThreadProcessId(h,out pid)!=ui || pid!=owner || GetAncestor(h,2)!=h ||
               wasForeground.ContainsKey(h) || GetForegroundWindow()==h || !IsWindowVisible(h) ||
               (attached!=IntPtr.Zero && attached!=h))return false;
            if(Protects(h))return true;
            Interlocked.Exchange(ref verified,h);
            OnEvent(IntPtr.Zero,Show,h,0,0,ui,0);
            return Protects(h);
        }
    }
    public bool Protects(IntPtr h){
        return Healthy && prepared && h!=IntPtr.Zero && h==Interlocked.CompareExchange(ref attached,IntPtr.Zero,IntPtr.Zero) &&
               Match(h) && !Active(h) && (GetWindowLongW(h,ExStyle)&NoActivate)!=0;
    }
    void Watch(){
        IntPtr msg=Marshal.AllocHGlobal(64),focus=IntPtr.Zero,events=IntPtr.Zero;
        try{
            worker=GetCurrentThreadId();
            PeekMessageW(msg,IntPtr.Zero,0,0,0);
            focus=SetWinEventHook(Foreground,Foreground,IntPtr.Zero,callback,owner,0,0);
            events=SetWinEventHook(Create,Name,IntPtr.Zero,callback,owner,ui,0);
            EnumThreadWindows(ui,(h,p)=>{existing.Add(h);return true;},IntPtr.Zero);
            if(focus==IntPtr.Zero || events==IntPtr.Zero || existing.Count==0)failed=true;
            ready.Set();
            while(!failed && !stop && GetMessageW(msg,IntPtr.Zero,0,0)>0){}
        }catch{failed=true;ready.Set();}
        finally{
            if(events!=IntPtr.Zero)UnhookWinEvent(events);
            if(focus!=IntPtr.Zero)UnhookWinEvent(focus);
            if(changed && Match(attached)){
                int style=GetWindowLongW(attached,ExStyle);
                if((style&NoActivate)!=0)SetWindowLongW(attached,ExStyle,style&~NoActivate);
            }
            Marshal.FreeHGlobal(msg);
        }
    }
    public void Dispose(){
        stop=true;
        if(worker!=0)PostThreadMessageW(worker,Quit,IntPtr.Zero,IntPtr.Zero);
        if(thread.Join(2500))ready.Dispose();
    }
}
