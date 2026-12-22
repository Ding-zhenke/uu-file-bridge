"""Do not use proxy settings in subprocesses. Audit the already running UU transport separately."""
import os
import threading
import json
import fnmatch

REPORT_HOSTS=('sentry.netease.com','sigma-a56xxfctlog-a56xxfct.proxima.nie.netease.com')

def missing_exceptions(overrides):
    rules=[p.strip().lower() for p in overrides.split(';') if p.strip()]
    return [h for h in REPORT_HOSTS if not any(fnmatch.fnmatchcase(h,p) for p in rules)]

def system_check():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings') as key:
        def value(name,default):
            try:return winreg.QueryValueEx(key,name)[0]
            except FileNotFoundError:return default
        if value('AutoConfigURL',''):
            raise RuntimeError('Proxy auto-config detected. Verify direct routing before use.')
        if value('ProxyEnable',0):
            missing=missing_exceptions(value('ProxyOverride',''))
            if missing:
                raise RuntimeError('System proxy enabled. Missing direct exceptions: '+', '.join(missing))
def read(ep):
    with open(r'\\.\pipe\MihomoParty\mihomo','r+b',buffering=0) as f:
        f.write(('GET /'+ep+' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n').encode())
        buf=b''
        try:
            while len(buf)<8000000:
                b=f.read(65536)
                if not b:break
                buf+=b
        except BrokenPipeError:pass
    h,body=buf.split(b'\r\n\r\n',1)
    if b'chunked' in h:
        out=b''
        while body:
            sz,body=body.split(b'\r\n',1);n=int(sz,16)
            if not n:break
            out+=body[:n];body=body[n+2:]
        body=out
    return json.loads(body)

def direct_env():
    for key in list(os.environ):
        if key.lower() in ('all_proxy','http_proxy','https_proxy','ftp_proxy','socks_proxy'):
            del os.environ[key]
    os.environ['NO_PROXY']='*'


def audit():
    import psutil
    system_check()
    processes={p.pid:(p.info['name'] or '').lower() for p in psutil.process_iter(['name'])}
    names=('gameviewer.exe','gameviewerserver.exe','uuyc-cli.exe','gameviewerservice.exe','gameviewerhealthd.exe')
    uu={i for i,n in processes.items() if n in names}
    if 'gameviewer.exe' not in processes.values():
        raise RuntimeError('Run in the interactive Windows session with UU open')
    proxy={i for i,n in processes.items() if n in ('tyty.exe','mihomo.exe')}
    active='tyty.exe' in processes.values()
    result={'tyty':active, 'uu_proxy_tcp':0}
    if not proxy:
        return result
    ports=set()
    if active:
        config=read('configs')
        if 'mode' not in config or config.get('tun',{}).get('enable'):
            raise RuntimeError('Check TYTY routing and TUN before transfer')
        ports.update(config.get(k) for k in ('port','socks-port','mixed-port'))
        result['tun']=False
        items=read('connections')['connections']
        for entry in items:
            m=entry['metadata']
            if (os.path.basename(m.get('process') or '').lower() in names
                    or (m.get('host') or '').lower() in REPORT_HOSTS
                    or (m.get('host') or '').lower().endswith(('.nrd.nie.163.com','uuyc.163.com'))):
                raise RuntimeError('UU traffic observed in TYTY')
    conns=psutil.net_connections(kind='tcp')
    ports.update(e.laddr.port for e in conns if e.pid in proxy and e.status=='LISTEN')
    for e in conns:
        if e.pid in uu and e.raddr and e.raddr.ip in ('127.0.0.1','::1','::ffff:127.0.0.1') and e.raddr.port in ports:
            raise RuntimeError('UU connected to a local proxy')
    return result


class DirectGuard:
    def __init__(self):
        self.error=None
        self.stop=threading.Event()
        self.count=0
        self.report={}
    def poll(self):
        try:
            self.report=audit()
            self.count+=1
        except Exception as err:
            self.error=err
    def loop(self):
        while not self.stop.wait(1.0):
            self.poll()
    def ensure(self):
        if self.error:raise RuntimeError('Direct-route check failed: '+str(self.error))
    def __enter__(self):
        self.poll()
        self.ensure()
        self.thread=threading.Thread(target=self.loop,daemon=True)
        self.thread.start()
        return self
    def __exit__(self,*exc):
        self.stop.set()
        self.thread.join(timeout=3)
