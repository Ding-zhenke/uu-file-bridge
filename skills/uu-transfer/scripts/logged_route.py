if __name__!="__main__":from direct import read
import ctypes,socket,struct,os,psutil,time,threading,winreg,json
from pathlib import Path
allowed={'sentry.netease.com','sigma-a56xxfctlog-a56xxfct.proxima.nie.netease.com'}
def tcp():
    buf=ctypes.create_string_buffer(1024*1024)
    for family,size in [(2,24),(23,56)]:
        n=ctypes.c_ulong(len(buf))
        if ctypes.windll.iphlpapi.GetExtendedTcpTable(buf,ctypes.byref(n),False,family,5,0):raise OSError('TCP snapshot')
        for pos in range(4,4+struct.unpack_from('I',buf)[0]*size,size):
            if family==2:
                state,ip,sport,rip,rport,pid=struct.unpack_from('IIIIII',buf,pos)
                local=(rip&255)==127
            else:
                sport=struct.unpack_from('I',buf,pos+20)[0]
                rport,state,pid=struct.unpack_from('III',buf,pos+44)
                local=buf[pos+24:pos+40] in (b'\0'*15+b'\1',b'\0'*10+b'\xff\xff\x7f\0\0\1')
            if state in (2,3,4,5,6,7,8,9) and pid:yield pid,state,socket.ntohs(sport),socket.ntohs(rport),local
class Watch:
    def __init__(self):
        self.error=None
        self.count=0
        self.end=threading.Event()
        self.seen={}
        self.used=set()
        self.lock=threading.Lock()
        self.report={}
        self.identities={}
    def audit(self):
        if self.count%6==0:
            self.identities={p.pid:(p.info['name'] or '').lower() for p in psutil.process_iter(['name'])}
            cfg=read('configs')
            if cfg.get('tun',{}).get('enable')!=False:raise ValueError('TUN or configuration unavailable')
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings') as key:
                if winreg.QueryValueEx(key,'ProxyEnable')[0]:
                    addr=winreg.QueryValueEx(key,'ProxyServer')[0]
                    if addr not in ('127.0.0.1:'+str(cfg['mixed-port']),'localhost:'+str(cfg['mixed-port'])):raise ValueError('unknown proxy')
            self.ports={cfg.get(k) for k in ('port','mixed-port','socks-port')} - {0,None}
        proxy={i for i,n in self.identities.items() if n in ('tyty.exe','mihomo.exe')}
        def subject(n):
            return n.startswith(('gameviewer','uuyc','cst design environment','cstsolver','solver_','cst solver','cst_micro','model3d'))
        apps={i for i,n in self.identities.items() if subject(n)}
        if not apps or not proxy:raise ValueError('missing process data')
        rows=list(tcp())
        ports=self.ports|{s for i,state,s,r,loop in rows if state==2 and i in proxy}
        hits={s for i,state,s,r,loop in rows if i in apps and loop and r in ports}
        # TCP establishment can precede publication of a matching proxy entry.
        # Require positive classification before returning from this sample.
        for trial in range(80):
            for item in read('connections')['connections']:
                m=item['metadata']
                h=(m.get('host') or '').lower().rstrip('.')
                proc=os.path.basename(m.get('process') or '').lower()
                port=int(m.get('sourcePort') or 0)
                if h in allowed and str(m.get('destinationPort'))=='443':
                    self.seen[port]=(h,time.monotonic())
                    self.used.add(h)
                elif subject(proc) or port in hits or h.endswith(('.nrd.nie.163.com','uuyc.163.com')):
                    raise RuntimeError('non-log UU proxy connection')
            unknown=[p for p in hits if p not in self.seen or time.monotonic()-self.seen[p][1]>10]
            if not unknown:break
            time.sleep(.04)
        if unknown:
            detail=next((self.identities[i],state,s) for i,state,s,r,loop in rows if s in unknown and i in apps)
            raise RuntimeError('unclassified proxy %s state=%d port=%d'%detail)
        self.count+=1
        self.report=dict(samples=self.count,logs=len(self.used),tun=False)
    def poll(self):
        with self.lock:
            try:self.audit()
            except Exception as e:self.error=str(e)[:55]
    def ensure(self):
        if self.error:raise RuntimeError(self.error)
    def loop(self):
        while not self.end.wait(.045):
            self.poll()
    def __enter__(self):
        self.poll()
        self.ensure()
        self.thread=threading.Thread(target=self.loop,daemon=True)
        self.thread.start()
        return self
    def __exit__(self,*args):
        self.end.set()
        self.thread.join(2)
def watch(root):
    w=Watch()
    until=time.monotonic()+1200
    while time.monotonic()<until and not (root/'stop').exists():
        w.poll()
        tmp=root/'watch.tmp'
        tmp.write_text(json.dumps([w.count,len(w.used),w.error,time.time()]))
        tmp.replace(root/'watch.json')
        time.sleep(.15)
    (root/'stopped').touch()
