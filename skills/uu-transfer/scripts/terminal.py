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
    def wait(self,pat,timeout=30,compact=False):
        end=time.monotonic()+timeout
        while True:
            clean=re.sub(r'\x1b\][^\x07]*\x07|\x1b\[[0-9;?]*[ -/]*[@-~]','',self.cache).replace('\r','').replace('\b','')
            if compact:clean=re.sub(r'\s+','',clean)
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
        self.runtime()
    def runtime(self):
        self.line(r"""$ufpy=$null;$ufc=@("$env:LOCALAPPDATA\UUFileBridge\runtime\Scripts\python.exe","$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe") + @(Get-Command python.exe,python3.exe -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object Source)""")
        self.line(r"""foreach($c in $ufc){if($c -notmatch 'WindowsApps' -and (Test-Path -LiteralPath $c -PathType Leaf) -and ((& $c -I -c 'import sys; print(int(sys.version_info >= (3,9)))') -eq '1')){$ufpy=$c;break}}""")
        self.line("Write-Output ('UUC'+'HECK:'+$env:COMPUTERNAME+':'+[bool]$ufpy+':'+$PSVersionTable.PSVersion.Major+':END')")
        m=self.wait(r'UUCHECK:([\w-]+):(True|False):(\d+):END')
        if m[2]!='True':raise RuntimeError('Python missing on remote')
        self.host=m[1]
        if not getattr(self,'check_peer',False):return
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
import base64,json,sys
if len(sys.argv)!=4:
    # Roll back only a successful, unacknowledged stage from this request.
    check(len(sys.argv)==6 and sys.argv[4]=='rollback','missing cache')
    saved=json.loads(base64.b64decode(sys.argv[5],validate=True))
    check(saved['token']==sys.argv[3],'wrong request')
    if saved['ok']:
        check(saved['action'] in ('pack','reserve'),'wrong stage')
        packed=saved['action']=='pack'
        check(operate('clean',saved['job'],role='out' if packed else 'in',
                      sha=saved['data']['sha'] if packed else None),'cleanup failed')
    print('OK')
    sys.exit(0)
args=json.loads(base64.b64decode(sys.argv[2]))
try:
    result={'ok':True,'data':operate(**args)}
except Exception as ex:
    result={'ok':False,'error':str(ex)[:240]}
result.update(token=sys.argv[3],action=args['action'],job=args['job'])
if args['action'] in ('deliver','confirm'):
    if result['ok']:
        raw=json.dumps([sys.argv[3],args['job'],args['action'],result['data']],sort_keys=True)
        print(hashlib.sha256(raw.encode()).hexdigest())
    else:
        print('FAILED')
else:
    print(base64.b64encode(json.dumps(result).encode()).decode())
"""

def encode(data):
    return base64.b64encode(data).decode('ascii')


class Remote(Term):
    def __enter__(self):
        try:
            self.ready()
            if getattr(self,'resumable',False):
                return self
            src=Path(__file__).with_name('payload.py').read_bytes()+RUNNER.encode()
            self.stage('ufcode',encode(zlib.compress(src)))
            self.line("& $ufpy -I -c 'import sys;print(109876500+43+int(sys.version_info>=(3,9)))'")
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

    def receipt(self,token,*,cached=False):
        # Read only the cached ASCII reply, including after a lost completion marker.
        def read(expr,pattern,delays):
            for seconds in delays:
                seed=uuid.uuid4().hex[:8]
                frame="('R'+'"+seed+"!'+("+expr+")+';')"
                # A redraw can obscure a marker. Repeat only a read-only reply
                # in the retry path, never the operation which produced it.
                self.line("Write-Output ("+frame+"*2)" if cached else "Write-Output "+frame)
                try:return self.wait('R'+seed+'!('+pattern+');',seconds,compact=True)[1]
                except TimeoutError:pass
            raise TimeoutError('Cached UU receipt unavailable')
        progress=getattr(self,'_receipt_progress',None)
        parts=[]
        if cached and progress and progress[0]==token:
            _,size,parts=progress
        elif cached:
            # DONE is a one-shot notification. The same shell still owns the reply.
            size=int(read('$ufreply.Length',r'\d+',(3,6)))
        else:
            try:size=int(self.wait('DONE'+token+r':(\d+);',250,compact=True)[1])
            except TimeoutError:size=int(read('$ufreply.Length',r'\d+',(15,30)))
        if not 0<size<=16000:raise ValueError('Invalid receipt length')
        # Keep only this request's prefix, including completed fallback chunks.
        # No data is trusted until the entire reply passes the SHA-256 check.
        self._receipt_progress=(token,size,parts)
        width=24 if cached else 48
        for i in range(sum(map(len,parts)),size,width):
            n=min(width,size-i)
            try:
                parts.append(read(f'$ufreply.Substring({i},{n})',r'[A-Za-z0-9+/=]{%d}'%n,(2,3)))
            except TimeoutError:
                # A narrow UU console can redraw long replies. Re-read only cached metadata.
                for j in range(i,i+n,16):
                    chunk=min(i+n-j,16)
                    parts.append(read(f'$ufreply.Substring({j},{chunk})',r'[A-Za-z0-9+/=]{%d}'%chunk,(3,6,12)))
        raw=''.join(parts)
        digest=hashlib.sha256(raw.encode()).hexdigest()
        expr='[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($ufreply))).Replace("-","")'
        # Keep the digest check and its response on short console lines.
        self.line("$ufdigest='';$ufdigest="+expr)
        if read("$ufdigest -eq '"+digest+"'",'True|False',(3,6,12))!='True':
            raise ValueError('Damaged UU receipt')
        self._receipt_progress=None
        return json.loads(base64.b64decode(raw,validate=True))

    def delivery(self,action,job,kwargs):
        # A single full SHA-256 binds the actual receipt to a fresh request and job.
        # Only the short digest crosses the PTY. Caller paths stay in the verified JSON.
        data=dict(path=str(Path(kwargs['dest'])/kwargs['name']),verified=True,
                  sha256=kwargs['sha'],tree=kwargs['content'])
        token=uuid.uuid4().hex
        expected=hashlib.sha256(json.dumps([token,job,action,data],sort_keys=True).encode()).hexdigest()
        self.stage('ufargs',encode(json.dumps(dict(action=action,job=job,**kwargs)).encode()))
        run="& $ufpy -I -u -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufcode $ufargs "+token
        self.line("$ufack='';$ufack="+run)
        # Read the full digest in short frames without replaying the delivery.
        parts=[]
        for offset in (0,32):
            for timeout in ((8,10,12) if action=='deliver' or offset else (60,120,60)):
                key=uuid.uuid4().hex[:8]
                self.line("Write-Output ('A'+'"+key+"!'+$(if($ufack -cmatch '^[a-f0-9]{64}$'){$ufack.Substring("+str(offset)+",32)}else{'FAILED'})+';')")
                try:
                    ack=self.wait('A'+key+r'!([a-f0-9]{32}|FAILED);',timeout,compact=True)[1]
                except TimeoutError:
                    continue
                if ack=='FAILED':raise RuntimeError('Remote '+action+' verification failed')
                parts.append(ack)
                break
            else:raise TimeoutError('No delivery receipt')
        if ''.join(parts)!=expected:raise ValueError('Invalid delivery receipt digest')
        return data

    def call(self,action,job,**kwargs):
        if action=='deliver':
            try:return self.delivery('deliver',job,kwargs)
            except (TimeoutError,ValueError):
                # The wire ZIP still exists until bridge.transfer finishes its finally.
                # Re-read both that archive and the delivered tree, without writing.
                result=self.delivery('confirm',job,kwargs)
                result['recovered']=True
                return result
        token=uuid.uuid4().hex
        self.stage('ufargs',encode(json.dumps(dict(action=action,job=job,**kwargs)).encode()))
        run="& $ufpy -I -u -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufcode $ufargs "+token
        self.line("$ufreply='';$ufreply="+run+";Write-Output ('DONE'+'"+token+":'+$ufreply.Length+';')")
        try:
            try:
                result=self.receipt(token)
            except TimeoutError:
                if action not in ('pack','reserve'):raise
                # No restaging, no replay of the command, and no new panel.
                for attempt,delay in enumerate((1,3),1):
                    time.sleep(delay)
                    notify=getattr(self,'on_receipt_retry',None)
                    if notify:notify(action,attempt)
                    try:
                        result=self.receipt(token,cached=True)
                        break
                    except TimeoutError:
                        if attempt==2:raise
            if (result['token'],result['action'],result['job'])!=(token,action,job):
                raise ValueError('Wrong UU receipt')
        except Exception as failure:
            if action in ('pack','reserve'):
                try:
                    self.line("$ufclean="+run+" rollback $ufreply;Write-Output ('C'+'"+token+"!'+$ufclean+';')")
                    self.wait('C'+token+'!OK;',90,compact=True)
                except Exception:
                    raise RuntimeError('Lost receipt, remote staging cleanup unconfirmed') from failure
            raise
        if not result['ok']:raise RuntimeError(result['error'])
        return result['data']
