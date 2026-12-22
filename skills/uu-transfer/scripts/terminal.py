"""UU terminal adapter. Only the installed payload module and fixed job data go over this channel."""
import base64, hashlib, json, queue, re, subprocess as sp, threading, time, uuid, zlib
from pathlib import Path

class Term:
    def __init__(self,cli,dev,name):
        from winpty import PtyProcess
        self.cli=cli
        self.dev=dev
        self.name=name
        self.p=PtyProcess.spawn([cli,'term','-d',self.dev,'new',name,'--shell','powershell'],dimensions=(32,180))
        self.q=queue.Queue()
        self.cache=''
        threading.Thread(target=self.reader,daemon=True).start()
    def reader(self):
        try:
            while True:
                s=self.p.read(32768)
                if s:self.q.put(s)
        except Exception: self.q.put(None)
    def send(self,s):
        self.p.write(s)
    def line(self,s):
        self.send(s+'\r')
    def wait(self,pat,timeout=30):
        end=time.monotonic()+timeout
        while True:
            clean=re.sub(r'\x1b\][^\x07]*\x07|\x1b\[[0-9;?]*[ -/]*[@-~]','',self.cache).replace('\r','').replace('\b','')
            m=re.search(pat,clean)
            if m:
                self.cache=clean[m.end():]
                return m
            if time.monotonic()>end: raise TimeoutError(pat)
            try:s=self.q.get(timeout=max(.01,end-time.monotonic()))
            except queue.Empty:raise TimeoutError(pat) from None
            if s is None:raise EOFError('Disconnected')
            self.cache=(self.cache+s)[-24000:]
    def ready(self):
        try:
            self.wait(r'PS\s*[A-Z]:\\[^\r\n>]*>',12)
        except TimeoutError:
            # A redraw can swallow the first prompt. Request a new one in this session only.
            self.line('')
            try:self.wait(r'PS\s*[A-Z]:\\[^\r\n>]*>',25)
            except TimeoutError:raise TimeoutError('UU terminal prompt unavailable before staging') from None
        self.line("Write-Output ('UUC'+'HECK:'+$env:COMPUTERNAME+':'+[bool](Get-Command python.exe -ErrorAction SilentlyContinue)+':'+$PSVersionTable.PSVersion.Major+':END')")
        m=self.wait(r'UUCHECK:([\w-]+):(True|False):(\d+):END')
        if m[2]!='True':raise RuntimeError('Python missing on remote')
        self.host=m[1]
        # Check the remote Windows user before staging the file helper.
        self.line(r"$ufGate='blocked';try{$ufP=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction Stop;if(!$ufP.ProxyEnable -and !$ufP.AutoConfigURL -and !$ufP.AutoDetect -and !(Get-ChildItem Env:|Where-Object {$_.Name -match '_PROXY$' -and $_.Name -ne 'NO_PROXY' -and $_.Value})){$ufGate='ok'}}catch{};Write-Output ('UF'+'ROUTE:'+$ufGate+';')")
        if self.wait(r'UFROUTE:(ok|blocked);')[1]!='ok':
            raise RuntimeError('Remote system proxy or unchecked proxy state')

    def close(self):
        try:
            if self.p.isalive():
                self.line('exit')
                for _ in range(25):
                    if not self.p.isalive():break
                    time.sleep(.2)
        finally:
            self.p.close(force=True)

# The payload source is bundled locally. Paths are passed only as JSON data.
RUNNER = """
import base64,json,sys,time
try:
    args=json.loads(base64.b64decode(sys.argv[2]))
    result={'ok':True,'data':operate(**args)}
except Exception as ex:
    result={'ok':False,'error':str(ex)[:240]}
out=base64.b64encode(json.dumps(result).encode()).decode()
for j in range(0,len(out),68):
    print('UFR'+sys.argv[3]+'_'+str(j//68)+':'+out[j:j+68]+';',flush=True)
    time.sleep(.055)
print('UFE'+sys.argv[3]+'_'+str(len(out))+';',flush=True)
"""

def encode(data):
    return base64.b64encode(data).decode('ascii')


class Remote(Term):
    def __enter__(self):
        try:
            self.ready()
            src=Path(__file__).with_name('payload.py').read_bytes()+RUNNER.encode()
            self.stage('ufcode',encode(zlib.compress(src)))
            self.line("if ((Get-Command python.exe).Source -notmatch 'WindowsApps') {python.exe -I -c 'import sys;print(109876500+43+int(sys.version_info>=(3,9)))'}")
            self.wait('109876544',15)
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self,*exc):
        self.close()

    def stage(self,var,data):
        # No user path or device label is interpolated into a shell command.
        if var not in ('ufcode','ufargs') or not re.fullmatch('[a-zA-Z0-9+/=]+',data):
            raise ValueError('Invalid frame')
        for trial in range(2):
            self.line('$'+var+"=''")
            for i in range(0,len(data),400):
                self.line('$'+var+"+='"+data[i:i+400]+"'")
                time.sleep(.12)
            nonce=uuid.uuid4().hex[:6]
            expected=hashlib.sha256(data.encode()).hexdigest()
            self.line("$h=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($"+var+"))).Replace('-','');Write-Output ('UF'+'"+nonce+":'+($h -eq '"+expected+"')+':'+$"+var+".Length+';')")
            m=self.wait('UF'+nonce+r':(True|False):(\d+);',30)
            if m[1]=='True':
                return
        raise ValueError(f'UU terminal frame integrity failure {var} {m[2]}/{len(data)}')

    def call(self,action,job,**kwargs):
        # Capture the existing runner's output once. Fetch individual frames on demand.
        token=uuid.uuid4().hex[:8]
        self.stage('ufargs',encode(json.dumps(dict(action=action,job=job,**kwargs)).encode()))
        self.line("$ufreply=@(python.exe -I -u -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufcode $ufargs "+token+");Write-Output ('DONE'+'"+token+":'+$ufreply.Count+';')")
        count=int(self.wait('DONE'+token+r':(\d+);',250)[1])
        if not 1<count<100:raise RuntimeError('bad frame count '+str(count))
        chunks=[]
        for j in range(count):
            for trial in range(3):
                seed=uuid.uuid4().hex[:5]
                self.line("Clear-Host;Write-Output ('R'+'"+seed+"!'+$ufreply["+str(j)+"])")
                try:
                    m=self.wait('R'+seed+'!UF([RE])'+token+r'_(\d+)(?::([A-Za-z0-9+/=]+))?;',2)
                    if m[1]=='E' or int(m[2])==j:break
                except TimeoutError:pass
            else:raise RuntimeError('receipt failed '+str(j))
            if m[1]=='E':
                s=''.join(chunks)
                if len(s)!=int(m[2]):raise ValueError('incomplete reply')
                result=json.loads(base64.b64decode(s,validate=True))
                if not result['ok']:raise RuntimeError(result['error'])
                return result['data']
            chunks.append(m[3])
        raise ValueError('missing receipt')
