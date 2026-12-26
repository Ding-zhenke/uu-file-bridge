"""Verify local saved filters without elevation. Keep temporary diagnostics separate."""
import ctypes
import contextlib
import hashlib
import json
import os
import socket
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path

import psutil
import direct
from payload import check
from terminal import Term

ROOT=Path(__file__).resolve().parent
HELPER=ROOT/'isolation'
SOURCE_HASH='153cb3ed8e0b5a9e021a3f0bf9d696b12ab965b390593576d9e060be7051d810'

def tcp():
    buf=ctypes.create_string_buffer(1024*1024)
    for family,size in [(2,24),(23,56)]:
        n=ctypes.c_ulong(len(buf))
        if ctypes.windll.iphlpapi.GetExtendedTcpTable(buf,ctypes.byref(n),False,family,5,0):
            raise OSError('TCP snapshot failed')
        for pos in range(4,4+struct.unpack_from('I',buf)[0]*size,size):
            if family==2:
                state,ip,sport,rip,rport,pid=struct.unpack_from('IIIIII',buf,pos)
                local=(rip&255)==127
            else:
                sport=struct.unpack_from('I',buf,pos+20)[0]
                rport,state,pid=struct.unpack_from('III',buf,pos+44)
                addr=buf[pos+24:pos+40]
                local=addr==b'\0'*15+b'\1' or addr.startswith(b'\0'*10+b'\xff\xff\x7f')
            if state in (2,3,4,5,6,7,8,9) and pid:
                yield pid,state,socket.ntohs(sport),socket.ntohs(rport),local

def configuration(ports):
    import winreg
    c=direct.read('configs')
    if c['tun']['enable'] is not False or c.get('allow-lan') or any(c.get(k) for k in ('redir-port','tproxy-port')):raise RuntimeError('Unknown interception mode')
    if set(filter(None,[c.get(k) for k in ('mixed-port','port','socks-port')]))!=ports:raise RuntimeError('Proxy ports changed')
    proxy_endpoints={host+':'+str(p) for p in ports for host in ('127.0.0.1','localhost','[::1]')}
    direct.system_check(proxy_endpoints)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings') as key:
        def value(name):
            try:return winreg.QueryValueEx(key,name)[0]
            except FileNotFoundError:return None
        server=value('ProxyServer')
        if value('ProxyEnable')!=1 or server not in proxy_endpoints or value('AutoConfigURL') or value('AutoDetect'):
            raise RuntimeError('Expected only TYTY as the manual system proxy')
        signature=(server,value('ProxyOverride'),c['mode'])
    proc=subprocess.run([os.path.join(os.environ['SystemRoot'],'System32','netsh.exe'),'winhttp','show','advproxy'],capture_output=True,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
    raw=proc.stdout.replace(b'\0',b'')
    if direct.legacy_winhttp(proc.args[0],raw,proxy_endpoints):
        config='native-win10'
    else:
        config=json.loads(raw[raw.index(b'{'):raw.rindex(b'}')+1].decode('utf8','replace'))
        flags=[config[k] for k in ('ProxyIsEnabled','AutoConfigIsEnabled','AutoDetect')]
        if (proc.returncode or not all(type(v) is bool for v in flags) or flags[1] or flags[2]
                or (flags[0] and config.get('Proxy') not in proxy_endpoints)):
            raise RuntimeError('Check WinHTTP advanced proxy configuration')
    if any((p.info['name'] or '').lower().startswith(direct.PROXY_NAMES) and (p.info['name'] or '').lower() not in ('mihomo.exe','tyty.exe') for p in psutil.process_iter(['name'])):
        raise RuntimeError('Unverified proxy agent')
    return signature,config


class Monitor:
    def __init__(self, pid, ports, mode):
        self.helper=psutil.Process(pid)
        self.ports=ports
        self.mode=mode
        self.stop=threading.Event()
        self.error=None
        self.samples=0
        self.other=set()
        self.hits=set()
        self.start=time.monotonic()
        self.last=self.start
        self.saved=False
        self.thread=threading.Thread(target=self.loop,daemon=True)

    @property
    def count(self):
        return self.samples

    @property
    def report(self):
        return dict(policy='direct-only',local_wfp=True,uu_proxy_tcp=len(self.hits))

    def poll(self):
        self.ensure()
        check(direct.check_mihomo()==self.ports,'Proxy ports changed')
        self.ensure()

    def loop(self):
        apps={}
        while not self.stop.is_set():
            try:
                if self.samples%8==0:
                    apps={p.pid:(p.info['name'] or '').lower() for p in psutil.process_iter(['name'])}
                check(self.helper.is_running(),'Isolation expired')
                for pid,state,source,dst,local in tcp():
                    if not local or dst not in self.ports:continue
                    if pid not in apps:
                        try:apps[pid]=psutil.Process(pid).name().lower()
                        except psutil.NoSuchProcess:continue
                    if apps[pid].startswith(('gameviewer','uuyc')):
                        self.hits.add(source)
                    elif state==5:self.other.add(pid)
                check(not self.hits,'UU proxy connection detected')
                if self.samples%4==0:
                    cfg=direct.read('configs')
                    check(cfg.get('mode')==self.mode and not cfg.get('allow-lan') and
                          direct.check_mihomo()==self.ports,'Proxy environment changed')
                if self.saved and self.samples%50==0:
                    configuration(self.ports)
                self.last=time.monotonic()
                self.samples+=1
            except Exception as exc:
                self.error=type(exc).__name__
                return
            self.stop.wait(.035)

    def ensure(self):
        now=time.monotonic()
        check(not self.error and self.thread.is_alive() and self.helper.is_running() and
              now-self.last<=6 and (self.saved or now-self.start<170),'Local monitor alert, stale sample or isolation expired')

    def baseline(self):
        self.thread.start()
        while self.samples<10 and time.monotonic()-self.start<16:
            self.ensure()
            time.sleep(.08)
        self.ensure()
        check(self.samples>=10,'Insufficient samples')

    def finish(self,report):
        self.stop.set()
        if self.thread.ident is not None:self.thread.join(6)
        report.update(samples=self.samples,other_proxy_processes=len(self.other),
                      uu_proxy_connections=len(self.hits),monitor_error=self.error)
        check(not self.error and not self.thread.is_alive() and not self.hits,'Check interrupted')


def peer_status(bridge,cli,device,monitor,report):
    """Limit the remote session to fixed, read-only queries. Never request elevation."""
    for attempt in (1,2):
        monitor.ensure()
        name='uuf-'+uuid.uuid4().hex[:12]+'-'+str(attempt)
        check(bridge.resolve(bridge.devices(cli),device['id'])==device,'Device changed')
        check(not bridge.terminal_present(cli,device['id'],name),'Session already exists')
        monitor.ensure()
        check(time.monotonic()-monitor.start<90,'Too little time left for a remote check')
        report['terminal_release']='unconfirmed'
        try:
            t=Term(cli,device['id'],name)
            try:
                try:t.wait(r'PS\s*[A-Z]:\\[^\r\n>]*>',30)
                except (EOFError,TimeoutError):
                    if attempt==1:continue
                    raise RuntimeError('Remote prompt unavailable') from None

                def query(expression):
                    monitor.ensure()
                    nonce=uuid.uuid4().hex[:6]
                    t.line("Write-Output ('UU'+'"+nonce+":'+("+expression+")+':DONE')")
                    return t.wait('UU'+nonce+r':([\w,.-]{1,128}):DONE',20)[1]

                check(query('$env:COMPUTERNAME').casefold()==device['name'].casefold(),
                      'Remote computer name does not match UU display name')
                t.line(r"$p=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction Stop")
                flags=query(r"@([bool]$p.ProxyEnable,[bool]$p.AutoConfigURL,[bool](Get-Process Tyty -EA 0),[bool](Get-Process mihomo -EA 0),($p.ProxyServer -match '^127\.0\.0\.1:\d+$')) -join ','").split(',')
                check(len(flags)==5 and set(flags)<={'True','False'},'Unexpected proxy report')
                info=dict(zip(('manual','pac','tyty','mihomo','loopback'),[v=='True' for v in flags]))
                info['admin']=query(r"([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)")=='True'
                if info['loopback']:
                    t.line("$apps=@(Get-Process GameViewer*,uuyc* -EA 0|ForEach-Object Id);$port=[int]($p.ProxyServer -split ':')[-1];$sockets=$null;try{$sockets=@(Get-NetTCPConnection -EA Stop|Where-Object {$_.OwningProcess -in $apps -and $_.RemotePort -eq $port}).Count}catch{}")
                    info['proxy_socket_snapshot']=int(query("$(if($null -eq $sockets){-1}else{$sockets})"))
                    if info['proxy_socket_snapshot']<0:info['proxy_socket_snapshot']=None
                info['tunnel_adapters']=int(query(r"@(Get-NetAdapter -EA Stop|Where-Object {$_.Status -eq 'Up' -and $_.Name -match 'tun|tyty|mihomo|clash|VPN|wireguard'}).Count"))
                report['peer_snapshot']=info
                return
            finally:t.close()
        finally:
            bridge.release_session(cli,device,name,report)


def run(args,report):
    import bridge
    report.update(command='route-check',activated=False)
    check(bool(args.device)==args.activate,'Use --activate and --device together')
    check(not args.peer or args.activate,'Remote diagnostics require --activate and --device')
    with guarded_client(report,args.activate) as (cli,monitor):
        if not args.activate:return
        device=bridge.resolve(bridge.devices(cli),args.device)
        report['online']=True
        monitor.ensure()
        if args.peer:peer_status(bridge,cli,device,monitor,report)
        else:time.sleep(8)
        monitor.ensure()
        report['stage']='sampled'


def prepare(remove=False):
    import bridge
    check(os.name=='nt' and ctypes.sizeof(ctypes.c_void_p)==8,'Requires 64-bit Windows Python')
    src=(HELPER/'UUIsolation.cs').read_bytes().replace(b'\r\n',b'\n')
    check(hashlib.sha256(src).hexdigest()==SOURCE_HASH,'Unexpected WFP source')
    cmd=[bridge.powershell(),'-NoProfile','-NonInteractive','-Command',
         "$ErrorActionPreference='Stop'; Import-Module -Name $env:UU_CHECK_MODULE; Start-UUCheck"]
    env=dict(os.environ,UU_CHECK_MODULE=str(HELPER/'UUIsolation.psm1'))
    if remove:return cmd,env,None,None,None,None
    cli=bridge.cli_path()
    cfg=direct.read('configs')
    ports={cfg.get(k) for k in ('mixed-port','port','socks-port')}-{0,None}
    check(ports and all(type(p) is int and 1024<=p<=65535 for p in ports),'Expected local TYTY proxy ports')
    before=configuration(ports)
    env['UU_ROUTE_CONFIG']=json.dumps(dict(bin=str(Path(cli).parent),ports=','.join(map(str,sorted(ports)))))
    return cmd,env,cli,ports,before,cfg['mode']


def manage(action,report,confirm_install=False):
    import bridge
    check(action in ('install','remove'),'Invalid setup action')
    check(not confirm_install or action=='install','Only installation supports --confirm-install')
    admin=ctypes.windll.shell32.IsUserAnAdmin()
    check(admin or confirm_install,'Open an administrator terminal once for local setup')
    with bridge.exclusive():
        cmd,env,*_=prepare(remove=action=='remove')
        cmd.extend(['-Policy',action.title()])
        if confirm_install and not admin:cmd.append('-ConfirmInstall')
        result=subprocess.run(cmd,env=env,capture_output=True,
                              timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.stdout.startswith(b'FAILED '):
            report['installer_exit']=int(result.stdout.split()[1])
        expected=b'INSTALLED' if action=='install' else b'REMOVED'
        check(result.returncode==0 and result.stdout.strip()==expected,'Local isolation setup failed')
        report.update(local_policy=expected.decode().lower())


@contextlib.contextmanager
def guarded_client(report,activate,verify=False):
    import bridge
    check(not (activate and verify),'Conflicting actions')
    report.update(activated=False)
    cmd,env,cli,ports,before,mode=prepare()
    if verify:cmd.extend(['-Policy','Verify'])
    if activate:cmd.append('-Activate')
    report.update(stage='preflight',planned_filters=len(ports)*14)
    with (contextlib.nullcontext() if verify else bridge.exclusive()),subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,env=env,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            signal=proc.stdout.readline().strip()
            if not activate and not verify:
                check(signal==b'CHECKED','Check UU signatures, Windows compiler and WFP layout')
                report['stage']='checked'
                yield cli,None
                return
            check(signal.startswith(b'ACTIVE '),'Local UU rules missing or changed. Run local-policy install once as administrator.'
                  if verify else 'Local WFP activation failed or was canceled')
            report.update(activated=activate,stage='sampling',saved_rules_verified=verify)
            monitor=Monitor(int(signal.split()[1]),ports,mode)
            monitor.saved=verify
            try:
                if verify:
                    allowed={host+':'+str(p) for p in ports for host in ('127.0.0.1','localhost','[::1]')}
                    direct.audit(allowed)
                monitor.baseline()
                yield cli,monitor
                monitor.ensure()
            finally:
                monitor.finish(report)
        finally:
            try:
                out,_=proc.communicate(input=b'\n' if proc.poll() is None else None,timeout=14)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise RuntimeError('Check helper expiry before retrying') from None
            except BrokenPipeError:
                out,_=proc.communicate(timeout=14)
            if report['activated']:
                report['filter_closed']=out.strip()==b'CLOSED' and proc.returncode==0
                check(report['filter_closed'],'Check temporary filter release')
            if report.get('saved_rules_verified'):
                report['verifier_closed']=out.strip()==b'CLOSED' and proc.returncode==0
                check(report['verifier_closed'],'Check local verifier shutdown')
            if report['stage']=='checked':check(proc.returncode==0,'Preflight cleanup failed')
            report['settings_unchanged']=configuration(ports)==before
            check(report['settings_unchanged'],'Proxy configuration changed during check')
