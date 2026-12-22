"""UU terminal transfer: no pointer, keyboard, clipboard, foreground or window API."""
import base64,hashlib,time,uuid,zlib
import contextlib,json
from pathlib import Path
from payload import check
from terminal import encode

@contextlib.contextmanager
def peer_watch(peer,job,report,timeout):
    report['peer_monitor_closed']=False
    source=Path(__file__).with_name('direct.py').read_text(encoding='utf8')
    source+='\nwatch(Path.cwd(),'+str(int(timeout)+900)+')'
    header="""import tempfile,subprocess,time,sys,json
from pathlib import Path
root=Path(tempfile.gettempdir())/""" + repr('uuf-monitor-'+job)+'\n'
    def check_remote():
        result=frame(peer,header+"""n,blocked,stamp=json.loads((root/'watch.json').read_text())
print('blocked' if blocked or not n or (root/'stopped').exists() or not 0<=time.time()-stamp<=5 else str(n))""")
        check(result.isdigit() and int(result)>0,'Remote direct-only check blocked or stale')
        report['peer_route']=dict(samples=int(result),policy='direct-only')
    runner="import zlib,base64;exec(zlib.decompress(base64.b64decode('"+encode(zlib.compress(source.encode()))+"')))"
    try:
        start=header+'worker='+repr(runner)+'\n'+"""root.mkdir()
proc=subprocess.Popen([sys.executable,'-I','-c',worker],cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
for _ in range(100):
    if (root/'watch.json').exists() or proc.poll()!=None:break
    time.sleep(.15)
if not (root/'watch.json').exists() and proc.poll()!=None:(root/'stopped').touch()
print('started' if (root/'watch.json').exists() else 'failed')"""
        check(frame(peer,start)=='started','remote route monitor unavailable')
        check_remote()
        yield check_remote
    finally:
        closed=frame(peer,header+"""(root/'stop').touch()
for _ in range(80):
    if (root/'stopped').exists():break
    time.sleep(.15)
if (root/'stopped').exists():
    for name in ['stop','stopped','watch.json','watch.tmp']:(root/name).unlink(missing_ok=True)
    root.rmdir()
print('closed' if not root.exists() else 'check')""")
        report['peer_monitor_closed']=closed=='closed'

def frame(t,source,timeout=30):
    # Only fixed code and validated job IDs are used here, never caller-supplied paths.
    t.stage('ufargs',encode(zlib.compress(source.encode())))
    token=uuid.uuid4().hex[:8]
    t.line("Clear-Host;$ufoutput=python.exe -I -u -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufargs;Write-Output ('RD'+'"+token+":'+$ufoutput+';')")
    return t.wait('RD'+token+r':([^;\r\n]*);',timeout)[1]

def check_time(deadline,guard):
    guard.ensure()
    if time.monotonic()>deadline:raise TimeoutError('terminal copy timeout')

def wire(t,guard,timeout,source,receive,direction,job):
    check(uuid.UUID(hex=job).hex==job,'invalid token')
    start=time.monotonic()
    deadline=start+timeout
    name='uuf-'+job+'.zip'
    base="from pathlib import Path\nimport tempfile,base64,zlib,sys\nroot=Path(tempfile.gettempdir())\n"
    role='in' if direction=='push' else 'out'
    base+="p=root/"+repr('uuf-'+role+'-'+job)+"/"+repr(name)+"\nassert not p.parent.lstat().st_file_attributes&1024\n"
    if direction=='pull':
        # Reuse the remote variable for an individual bounded block of the archive.
        read=base+"""assert not p.lstat().st_file_attributes&1024
with p.open('rb') as f:
    f.seek(int(sys.argv[2]))
    print(base64.b64encode(zlib.compress(f.read(65536))).decode())"""
        t.stage('ufargs',encode(zlib.compress(read.encode())))
        t.line("function Send-UUBlock([int]$a,[int]$n,[string]$k){$v=$blob.Substring($a,$n);$h=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($v))).Replace('-','').Substring(0,12);Clear-Host;[Console]::WriteLine('BG'+$k+':'+$h+':'+[regex]::Replace($v,'(.{92})',('$1'+[char]10))+';END')}")
        with (Path(receive)/name).open('xb') as out:
            while True:
                check_time(deadline,guard)
                t.line("Clear-Host;$blob=python.exe -I -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufargs "+str(out.tell())+";Write-Output ('U'+'BLOB:'+$blob.Length+';')")
                n=int(t.wait(r'UBLOB:(\d+);',30)[1])
                check(0<n<100000,'peer read failed')
                offset=0
                parts=[]
                while offset<n:
                    check_time(deadline,guard)
                    for trial in range(6):
                        size=min(n-offset,max(92,1656>>trial))
                        key=uuid.uuid4().hex[:6]
                        t.line("Send-UUBlock "+str(offset)+" "+str(size)+" '"+key+"'")
                        try:m=t.wait('BG'+key+r':([0-9A-F]{12}):([^;]+);END',4)
                        except TimeoutError:continue
                        val=''.join(m[2].split())
                        if len(val)==size and hashlib.sha256(val.encode()).hexdigest()[:12].upper()==m[1]:break
                    else:raise RuntimeError('block integrity failure')
                    parts.append(val)
                    offset+=size
                chunk=zlib.decompress(base64.b64decode(''.join(parts),validate=True))
                check(len(chunk)<=65536,'invalid block')
                out.write(chunk)
                if len(chunk)<65536:break
        t.line("Remove-Variable blob;Remove-Item -LiteralPath Function:\\Send-UUBlock")
    else:
        check(direction=='push','bad direction')
        writer=base+"""block=zlib.decompress(base64.b64decode(sys.argv[2]))
pos=int(sys.argv[3])
if pos:
    assert not p.lstat().st_file_attributes&1024 and p.stat().st_size==pos
with p.open('ab' if pos else 'xb') as f:f.write(block)
print('UBWR'+str(p.stat().st_size)+';')"""
        t.stage('ufargs',encode(zlib.compress(writer.encode())))
        t.line('$ufwriter=$ufargs')
        with (Path(source)/name).open('rb') as src:
            while True:
                check_time(deadline,guard)
                pos=src.tell()
                data=src.read(4096)
                if not data:break
                t.stage('ufargs',encode(zlib.compress(data)))
                t.line("Clear-Host;python.exe -I -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufwriter $ufargs "+str(pos))
                check(int(t.wait(r'UBWR(\d+);',30)[1])==src.tell(),'remote write failed')
    guard.ensure()
    return dict(job=job,state='verified-wire',seconds=round(time.monotonic()-start,4))
