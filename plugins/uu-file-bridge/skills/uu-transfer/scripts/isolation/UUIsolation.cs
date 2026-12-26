// Windows x64. --hold is temporary. Only explicit --install/--remove change saved rules.
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Security.AccessControl;

internal static class UUIsolation {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  struct Display { public string name, description; }
  [StructLayout(LayoutKind.Sequential)]
  struct Session {
    public Guid key; public Display display;
    public uint flags, wait, process; public IntPtr sid, user; public int kernel;
  }
  [StructLayout(LayoutKind.Sequential)]
  struct Value { public uint type; public IntPtr data; }
  [StructLayout(LayoutKind.Sequential)]
  struct Condition {
    public Guid id; public uint match; public Value val;
    public Condition(string key, uint op, uint type, IntPtr data) {
      id=new Guid(key); match=op; val=new Value{type=type,data=data};
    }
  }
  [StructLayout(LayoutKind.Sequential)]
  struct Filter {
    public Guid key; public Display display; public uint flags; public IntPtr provider;
    public uint size; public IntPtr blob; public Guid layer, sub; public Value weight;
    public uint count; public IntPtr conditions; public uint action; public Guid actionId;
    public ulong contextA,contextB; public IntPtr reserved; public ulong id; public Value effective;
  }
  const string W="fwpuclnt.dll";
  [DllImport(W)] static extern uint FwpmEngineOpen0(IntPtr server, uint auth, IntPtr credentials, ref Session session,out IntPtr engine);
  [DllImport(W)] static extern uint FwpmEngineClose0(IntPtr engine);
  [DllImport(W)] static extern uint FwpmTransactionBegin0(IntPtr engine,uint flags);
  [DllImport(W)] static extern uint FwpmTransactionCommit0(IntPtr engine);
  [DllImport(W)] static extern uint FwpmTransactionAbort0(IntPtr engine);
  [DllImport(W,CharSet=CharSet.Unicode,ExactSpelling=true)] static extern uint FwpmGetAppIdFromFileName0(string file,out IntPtr address);
  [DllImport(W)] static extern void FwpmFreeMemory0(ref IntPtr data);
  [DllImport(W)] static extern uint FwpmFilterAdd0(IntPtr engine,ref Filter f,IntPtr security,out ulong id);
  [DllImport(W)] static extern uint FwpmFilterGetById0(IntPtr engine,ulong id,out IntPtr ptr);
  [DllImport(W)] static extern uint FwpmFilterGetByKey0(IntPtr engine,ref Guid key,out IntPtr ptr);
  [DllImport(W)] static extern uint FwpmFilterDeleteByKey0(IntPtr engine,ref Guid key);
  const string Label="UU File Bridge - local proxy block v1";
  static Guid Slot(int index){
    return new Guid("839c8abc-435f-46d4-bb56-84e02b0f"+index.ToString("x4"));
  }
  static void Remove(IntPtr h){
    for(int i=0;i<42;i++){
      IntPtr raw; Guid key=Slot(i);
      uint code=FwpmFilterGetByKey0(h,ref key,out raw);
      if(code==0x80320003)continue; // FWP_E_FILTER_NOT_FOUND
      Check(code);
      try {
        Filter f=(Filter)Marshal.PtrToStructure(raw,typeof(Filter));
        if(f.display.name!=Label || f.action!=0x1001 || f.count!=3 || (f.flags&1)==0)
          throw new Exception("Unexpected rule owner");
      } finally { FwpmFreeMemory0(ref raw); }
      Check(FwpmFilterDeleteByKey0(h,ref key));
    }
  }
  static bool SameApp(IntPtr a,IntPtr b){
    int size=Marshal.ReadInt32(a);
    if(size<=0 || size!=Marshal.ReadInt32(b))return false;
    IntPtr left=Marshal.ReadIntPtr(a,8),right=Marshal.ReadIntPtr(b,8);
    for(int i=0;i<size;i++)if(Marshal.ReadByte(left,i)!=Marshal.ReadByte(right,i))return false;
    return true;
  }
  static void Verify(Filter f,Filter expected,Condition[] terms){
    if(f.key!=expected.key || f.layer!=expected.layer || f.sub!=expected.sub ||
       f.action!=expected.action || f.count!=3 || f.display.name!=Label || (f.flags&0x21)!=1)
      throw new Exception("Missing or disabled block");
    int matched=0;
    for(int i=0;i<3;i++){
      Condition c=(Condition)Marshal.PtrToStructure(IntPtr.Add(f.conditions,40*i),typeof(Condition));
      for(int j=0;j<3;j++){
        Condition t=terms[j];
        if(c.id==t.id && c.match==t.match && c.val.type==t.val.type &&
          (j==0 ? SameApp(c.val.data,t.val.data) :
           (c.val.data.ToInt64() & (j==1 ? 0xffffffffL : 0xffffL))==t.val.data.ToInt64()))
          matched|=1<<j;
      }
    }
    if(matched!=7)throw new Exception("Application or proxy port changed");
  }
  static uint status;
  static void Check(uint error) {
    if(error!=0){status=error;throw new InvalidOperationException("WFP status "+error);}
  }
  static readonly string[] Files={"GameViewer.exe","GameViewerServer.exe","GameViewerHealthd.exe",
    "GameViewerService.exe","GameViewerLauncher.exe","uuyc-cli.exe","uuyc-mux.exe"};
  static readonly Guid[] Layers={new Guid("c38d57d1-05a7-4c33-904f-7fbceee60e82"),new Guid("4a72393b-319f-44bc-84c3-ba54dcb3b6b4")};
  static void Rule(IntPtr h,IntPtr app,Guid layer,ushort port,string action,int index){
    // Application identity AND local loopback AND exact proxy destination port.
    Condition[] terms={
      new Condition("d78e1e87-8644-4ea5-9437-d809ecefc971",0,12,app),
      new Condition("632ce23b-5167-435c-86d7-e903684aa80c",6,3,(IntPtr)1),
      new Condition("c35a604d-d22b-4e1a-91b4-68f674ee674b",0,2,(IntPtr)port)};
    GCHandle mem=GCHandle.Alloc(terms,GCHandleType.Pinned);
    try {
      Filter f=new Filter();
      f.key=Guid.NewGuid(); f.display.name="UU direct check (temporary)";
      f.layer=layer; f.sub=new Guid("eebecc03-ced4-4380-819a-2734397b2b74");
      f.count=3; f.conditions=mem.AddrOfPinnedObject(); f.action=0x1001; // FWP_ACTION_BLOCK
      if(action=="--check")return;
      if(action=="--install" || action=="--verify"){
        f.key=Slot(index); f.display.name=Label; f.flags=1;
        if(action=="--install"){
          // Local users can inspect these filters. Only administrators and SYSTEM manage them.
          // FWPM_ACTRL_READ = 0x80. No write, delete, ownership or ACL access for users.
          var sd=new RawSecurityDescriptor("D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;0x00000080;;;BU)");
          byte[] bytes=new byte[sd.BinaryLength];sd.GetBinaryForm(bytes,0);
          GCHandle acl=GCHandle.Alloc(bytes,GCHandleType.Pinned);
          try { ulong added;Check(FwpmFilterAdd0(h,ref f,acl.AddrOfPinnedObject(),out added)); }
          finally { acl.Free(); }
        }
        IntPtr saved;Check(FwpmFilterGetByKey0(h,ref f.key,out saved));
        try { Verify((Filter)Marshal.PtrToStructure(saved,typeof(Filter)),f,terms); }
        finally { FwpmFreeMemory0(ref saved); }
        return;
      }
      ulong id; Check(FwpmFilterAdd0(h,ref f,IntPtr.Zero,out id));
      IntPtr raw; Check(FwpmFilterGetById0(h,id,out raw));
      try {
        Filter back=(Filter)Marshal.PtrToStructure(raw,typeof(Filter));
        if(back.key!=f.key || back.count!=3 || back.layer!=layer || back.action!=f.action)
          throw new Exception("Readback failed");
      } finally { FwpmFreeMemory0(ref raw); }
    } finally { mem.Free(); }
  }
  static int Main(string[] args){
    IntPtr h=IntPtr.Zero;
    try {
      if(args.Length<1)return 11;
      string action=args[0];
      bool test=action=="--check",hold=action=="--hold",verify=action=="--verify";
      bool remove=action=="--remove",install=action=="--install";
      if(!(test||hold||verify||remove||install) || args.Length!=(remove?1:verify?5:hold?4:3))return 11;
      var parent=verify?System.Diagnostics.Process.GetProcessById(Int32.Parse(args[4])):null;
      if(IntPtr.Size!=8 || Marshal.SizeOf(typeof(Filter))!=200 || Marshal.SizeOf(typeof(Session))!=72 ||
         Marshal.SizeOf(typeof(Condition))!=40 || Marshal.OffsetOf(typeof(Filter),"conditions").ToInt32()!=120)
        return 12;
      if(!test){
        Session s=new Session();s.display.name=Label;s.flags=hold?1u:0u;s.wait=4000;
        Check(FwpmEngineOpen0(IntPtr.Zero,10,IntPtr.Zero,ref s,out h));
      }
      if(remove){
        Check(FwpmTransactionBegin0(h,0));
        try { Remove(h);Check(FwpmTransactionCommit0(h)); }
        catch { FwpmTransactionAbort0(h);throw; }
        return 0;
      }
      string root=Path.GetFullPath(args[1]);
      if(root.StartsWith(@"\\")||!String.Equals(Path.GetFileName(root),"bin",StringComparison.OrdinalIgnoreCase))return 13;
      string[] ports=args[2].Split(',');
      if(ports.Length>3 || ports.Length<1)return 14;
      foreach(string port in ports)if(UInt16.Parse(port)<1024)return 14;
      EventWaitHandle ready=null,end=null;
      if(hold||verify){
        string tag="Local\\UUCheck-"+Guid.ParseExact(args[3],"N").ToString("N");
        ready=EventWaitHandle.OpenExisting(tag+"-ready",EventWaitHandleRights.Modify);
        end=EventWaitHandle.OpenExisting(tag+"-end",EventWaitHandleRights.Synchronize);
      }
      bool write=install||hold;
      do {
      if(write)Check(FwpmTransactionBegin0(h,0));
      int n=0;
      try{
        if(install)Remove(h);
        foreach(string name in Files){
          string path=Path.Combine(root,name);
          if(!File.Exists(path) || (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new Exception("Missing application");
          IntPtr app;Check(FwpmGetAppIdFromFileName0(path,out app));
          try{
            foreach(string port in ports)foreach(Guid layer in Layers){Rule(h,app,layer,UInt16.Parse(port),action,n);++n;}
          }finally{FwpmFreeMemory0(ref app);}
        }
        if(write)Check(FwpmTransactionCommit0(h));
      }catch{if(write)FwpmTransactionAbort0(h);throw;}
      if(install)return 0;
      if(test){Console.WriteLine("Dry run, no filters installed. Rules: "+n);return 0;}
      ready.Set();
      if(hold){end.WaitOne(TimeSpan.FromMinutes(3));return 0;}
      } while(!end.WaitOne(2000) && !parent.HasExited);
      return 0;
    }catch(Exception ex){
      Console.Error.WriteLine(ex.GetType().Name+" "+ex.Message);
      return status!=0 ? unchecked((int)status):15;
    }finally{if(h!=IntPtr.Zero)FwpmEngineClose0(h);}
  }
}
