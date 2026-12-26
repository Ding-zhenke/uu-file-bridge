"""Strict, read-only proxy checks shared by the initiating and receiving PCs."""
import ctypes
import ipaddress
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

REPORT_HOSTS=('sentry.netease.com','sigma-a56xxfctlog-a56xxfct.proxima.nie.netease.com')
PROXY_NAMES=('tyty','mihomo','clash','sing-box','singbox','v2ray','xray','shadowsocks',
             'hysteria','privoxy','proxifier','proxycap','nekoray','nekobox','flclash',
             'socks5','gost.exe','mitmproxy','fiddler','charles.exe','tun2socks','warp-svc')


def proxy_key(k):
    return k.lower().endswith('_proxy') and k.lower()!='no_proxy'


def direct_env():
    for key in list(os.environ):
        if proxy_key(key) or key.lower()=='no_proxy':
            del os.environ[key]
    os.environ['NO_PROXY']='*'


class ManualProxy(RuntimeError):
    pass


def require_clean(manual,pac,auto,winhttp):
    if manual:raise ManualProxy('Direct only: Windows system proxy enabled')
    if pac or auto:raise RuntimeError('Direct only: PAC or automatic proxy discovery enabled')
    if winhttp:raise RuntimeError('Direct only: WinHTTP proxy enabled')


def protected_endpoint(value,allowed):
    if not allowed or not isinstance(value,str):return False
    scheme,sep,addr=value.casefold().partition('://')
    if not sep:return scheme in allowed
    return scheme in ('http','https','socks','socks5','socks5h') and addr.removesuffix('/') in allowed


def system_check(allowed=()):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings') as key:
        def value(name):
            try:return winreg.QueryValueEx(key,name)[0]
            except FileNotFoundError:return None
        require_clean(value('ProxyEnable') and value('ProxyServer') not in allowed,
                      value('AutoConfigURL'),value('AutoDetect'),False)
    for hive,path in [(winreg.HKEY_CURRENT_USER,'Environment'),
                      (winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')]:
        with winreg.OpenKey(hive,path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name,val,_=winreg.EnumValue(key,i)
                if proxy_key(name) and val and not protected_endpoint(val,allowed):
                    raise RuntimeError('Direct only: persistent proxy environment detected')
    # WinINet's effective connection settings include automatic detection and VPN profiles.
    class User(ctypes.Structure):
        _fields_=[('auto',ctypes.c_int),('pac',ctypes.c_void_p),('proxy',ctypes.c_void_p),('bypass',ctypes.c_void_p)]
    class Machine(ctypes.Structure):
        _fields_=[('access',ctypes.c_uint32),('proxy',ctypes.c_void_p),('bypass',ctypes.c_void_p)]
    user,machine=User(),Machine()
    api=ctypes.windll.winhttp
    try:
        if not api.WinHttpGetIEProxyConfigForCurrentUser(ctypes.byref(user)):
            raise RuntimeError('Cannot verify active user proxy settings')
        if not api.WinHttpGetDefaultProxyConfiguration(ctypes.byref(machine)):
            raise RuntimeError('Cannot verify WinHTTP default settings')
        def known(pointer):
            return bool(pointer and allowed and ctypes.wstring_at(pointer) in allowed)
        require_clean(user.proxy and not known(user.proxy),user.pac,user.auto,
                      not ((machine.access==1 and not machine.proxy) or
                           (machine.access==3 and known(machine.proxy))))
    finally:
        for p in (user.pac,user.proxy,user.bypass,machine.proxy,machine.bypass):
            if p:ctypes.windll.kernel32.GlobalFree(ctypes.c_void_p(p))


def legacy_settings():
    import winreg
    key=r'SOFTWARE\Microsoft\Windows\CurrentVersion\Internet Settings\Connections'
    for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_READ|view) as k:
                data,kind=winreg.QueryValueEx(k,'WinHttpSettings')
        except FileNotFoundError:
            continue
        if kind!=winreg.REG_BINARY or len(data)<12 or int.from_bytes(data[8:12],'little')!=1:
            raise RuntimeError('Cannot confirm direct WinHTTP registry settings')


def legacy_winhttp(exe,raw,allowed=()):
    # Only use the native API path when Win10 itself lacks the advproxy verb.
    if b'{' in raw or b'}' in raw or not hasattr(sys,'getwindowsversion'):
        return False
    version=sys.getwindowsversion()
    if version.major!=10 or not 10240<=version.build<22000 or version.product_type!=1:
        return False
    help_result=subprocess.run([str(exe),'winhttp','show','?'],capture_output=True,
                               timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
    help_text=help_result.stdout.replace(b'\0',b'').lower()
    if help_result.returncode or b'proxy' not in help_text or b'advproxy' in help_text:
        return False
    # Recheck both active per-user settings (including PAC/WPAD) and WinHTTP defaults.
    system_check(allowed)
    legacy_settings()
    result=subprocess.run([str(exe),'winhttp','show','proxy'],capture_output=True,
                          timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
    text=result.stdout.replace(b'\0',b'')
    if result.returncode or not (b'direct access (no proxy server)' in text.lower()
            or any('直接访问' in result.stdout.decode(enc,'ignore') and
                   '没有代理服务器' in result.stdout.decode(enc,'ignore')
                   for enc in ('utf8','gbk','utf-16le'))):
        raise RuntimeError('Cannot confirm direct WinHTTP proxy state')
    return True


def advanced_check():
    exe=Path(os.environ['SystemRoot'])/'System32'/'netsh.exe'
    proc=subprocess.run([str(exe),'winhttp','show','advproxy'],capture_output=True,timeout=8,
                        creationflags=subprocess.CREATE_NO_WINDOW)
    # netsh localizes its header. Only parse the JSON flags, never log endpoints.
    raw=proc.stdout.replace(b'\0',b'')
    if legacy_winhttp(exe,raw):
        return 'native-win10'
    try:
        cfg=json.loads(raw[raw.index(b'{'):raw.rindex(b'}')+1].decode('utf8','replace'))
        flags=[cfg[k] for k in ('ProxyIsEnabled','AutoConfigIsEnabled','AutoDetect')]
        if proc.returncode or not all(type(v) is bool for v in flags):raise ValueError()
    except (ValueError,KeyError,TypeError):
        raise RuntimeError('Cannot verify WinHTTP advanced settings') from None
    require_clean(False,flags[1],flags[2],flags[0])
    return 'advproxy'


def read(ep):
    for attempt in range(21):
        try:
            pipe=open(r'\\.\pipe\MihomoParty\mihomo','r+b',buffering=0)
            break
        except OSError as exc:
            if exc.errno!=22 or attempt==20:raise
            time.sleep(.025)
    with pipe as f:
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

def check_mihomo():
    cfg=read('configs')
    if cfg.get('tun',{}).get('enable') is not False or any(cfg.get(k) for k in ('redir-port','tproxy-port')):
        raise RuntimeError('Direct only: TUN, interception or unknown configuration')
    for item in read('connections')['connections']:
        meta=item['metadata']
        host=(meta.get('host') or '').lower().rstrip('.')
        if (os.path.basename(meta.get('process') or '').lower().startswith(('gameviewer','uuyc'))
                or host in REPORT_HOSTS or host.endswith(('.nrd.nie.163.com','.uuyc.163.com')) or host=='uuyc.163.com'):
            raise RuntimeError('Direct only: UU traffic detected in TYTY')
    return {cfg.get(k) for k in ('port','socks-port','mixed-port')}-{None,0}


def inspect_tcp(rows,apps,proxies,ports):
    listeners={e.laddr.port for e in rows if e.pid in proxies and e.status=='LISTEN'}|ports
    for e in rows:
        if e.pid not in apps or not e.raddr:continue
        ip=ipaddress.ip_address(e.raddr.ip.split('%')[0])
        ip=getattr(ip,'ipv4_mapped',None) or ip
        if ip.is_loopback and e.raddr.port in listeners:
            raise RuntimeError('Direct only: UU connected to proxy listener')


def audit(allowed=()):
    import psutil
    system_check(allowed)
    if any(proxy_key(k) and v for k,v in os.environ.items()):
        raise RuntimeError('Direct only: proxy environment detected')
    processes={p.pid:(p.info['name'] or '').lower() for p in psutil.process_iter(['name'])}
    apps={i for i,n in processes.items() if n.startswith(('gameviewer','uuyc'))}
    if not apps:raise RuntimeError('UU process unavailable for route inspection')
    proxies={i for i,n in processes.items() if n.startswith(PROXY_NAMES)}
    for name,stat in psutil.net_if_stats().items():
        if stat.isup and (name.lower().startswith(('tun','tap-')) or any(t in name.casefold() for t in ('wintun','wireguard','clash','mihomo','tyty','tun2socks','sing-box','vpn','tailscale','zerotier','cloudflare warp'))):
            raise RuntimeError('Direct only: active tunnel adapter')
    monitored=any(processes[i] in ('tyty.exe','mihomo.exe') for i in proxies)
    if any(processes[i] not in ('tyty.exe','mihomo.exe') for i in proxies):
        raise RuntimeError('Direct only: unverified proxy application active')
    ports=check_mihomo() if monitored else set()
    inspect_tcp(psutil.net_connections(kind='tcp'),apps,proxies,ports)
    return dict(policy='direct-only',tyty=monitored,uu_proxy_tcp=0)


class DirectGuard:
    def __init__(self):
        self.error=None
        self.stop=threading.Event()
        self.count=0
        self.report={}
        self.lock=threading.Lock()
        self.next_advanced=0
        self.backend=None
    def poll(self):
        with self.lock:
            if self.error:return
            try:
                self.report=audit()
                if time.monotonic()>=self.next_advanced:
                    self.backend=advanced_check()
                    self.next_advanced=time.monotonic()+15
                self.report['winhttp']=self.backend
                self.count+=1
            except Exception as err:
                self.error=str(err) or 'Unknown route check failure'
    def loop(self):
        while not self.stop.wait(.35):
            self.poll()
            if self.error:return
    def ensure(self):
        if self.error:raise RuntimeError('Direct-route check failed: '+self.error)
    def __enter__(self):
        self.poll()
        self.ensure()
        self.thread=threading.Thread(target=self.loop,daemon=True)
        self.thread.start()
        return self
    def __exit__(self,*exc):
        self.stop.set()
        self.thread.join(timeout=10)
        if not exc[0]:self.ensure()


def watch(root,limit):
    guard=DirectGuard()
    until=time.monotonic()+limit
    while time.monotonic()<until and not (root/'stop').exists():
        guard.poll()
        tmp=root/'watch.tmp'
        tmp.write_text(json.dumps([guard.count,bool(guard.error),time.time()]))
        tmp.replace(root/'watch.json')
        if guard.error:break
        time.sleep(.35)
    (root/'stopped').touch()
