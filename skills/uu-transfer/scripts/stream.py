"""UU terminal protocol. Only fixed operations on the selected source or destination."""
import base64, hashlib, json, sys, time, uuid, zlib
from pathlib import Path
import checkpoint as fs
from payload import check, summary

SERVER=r"""
import sys,zlib
source=sink=None
def request(op,a):
    global source,sink
    if op=='source':
        source=Source(*a)
        return [len(source.meta),digest(source.meta)]
    if op=='sink':
        sink=Sink(*a)
        return True
    if op=='read':return base64.b64encode(source.read(*a)).decode()
    if op=='prefix':return source.prefix(*a)
    if op=='verify':return source.verify()
    if op=='begin':return sink.begin(*a)
    if op=='write':return sink.write(a[0],base64.b64decode(a[1],validate=True))
    if op=='finish_file':return sink.finish_file()
    if op=='commit':return sink.commit()
    raise ValueError('operation')
print('UUFRAME1!',flush=True)
for line in sys.stdin:
    if line.strip()=='end':break
    try:
        token,h,x=line.split()
        data=base64.b64decode(x,validate=True)
        if digest(data)!=h:continue
        op,a=json.loads(data)
    except Exception:continue
    try:result=[True,request(op,a)]
    except Exception as e:result=[False,str(e) if isinstance(e,ValueError) else type(e).__name__]
    b=zlib.compress(json.dumps(result).encode(),1)
    text='UX'+token+'!'+digest(b)+':'+base64.b64encode(b).decode()+';END'
    print('\x1b[2J\x1b[H'+'\n'.join(text[i:i+92] for i in range(0,len(text),92)),flush=True)
"""

def program():
    root=Path(__file__).parent
    return (root/'payload.py').read_bytes().split(b'def work(')[0]+(root/'checkpoint.py').read_bytes()+SERVER.encode()

class Proxy:
    def __init__(self,term,guard,deadline):
        self.term,self.guard,self.deadline=term,guard,deadline
        term.stage('ufcode',base64.b64encode(zlib.compress(program())).decode())
        term.line("& $ufpy -I -u -c 'import zlib,sys,base64;exec(zlib.decompress(base64.b64decode(sys.argv[1])))' $ufcode")
        term.wait('UUFRAME1!',30)

    def request(self,op,*args):
        data=json.dumps([op,args],separators=(',',':')).encode()
        for attempt in range(4):
            self.guard()
            if time.monotonic()>=self.deadline:raise TimeoutError('transfer timeout')
            token=uuid.uuid4().hex[:12]
            self.term.line(token+' '+fs.digest(data)+' '+base64.b64encode(data).decode())
            try:
                m=self.term.wait('UX'+token+r'!([a-f0-9]{64}):([A-Za-z0-9+/=]+);END',
                    min(max(.1,self.deadline-time.monotonic()),120 if op in ('source','verify','commit','finish_file','prefix','begin') else 5),True)
                wire=base64.b64decode(m[2],validate=True)
                if fs.digest(wire)!=m[1]:raise ValueError('wire')
            except (ValueError,TimeoutError):
                if op=='commit':raise RuntimeError('check destination before retrying commit')
                continue
            ok,val=json.loads(zlib.decompress(wire))
            check(ok,str(val))
            self.guard()
            return val
        raise TimeoutError('UU frame failed')

    def read(self,*args):
        return base64.b64decode(self.request('read',*args),validate=True)
    def write(self,off,data):
        return self.request('write',off,base64.b64encode(data).decode())
    def begin(self,*a):return self.request('begin',*a)
    def prefix(self,*a):return self.request('prefix',*a)
    def finish_file(self):return self.request('finish_file')
    def verify(self):return self.request('verify')
    def commit(self):return self.request('commit')

def transfer(source,sink,entries,guard,report,block):
    total=files=skipped=0
    tree=summary(entries)
    for i,(key,value) in enumerate(entries.items()):
        guard()
        if value is None:
            sink.begin(key,0,None)
            continue
        size,_,digest=value
        off,existing=sink.begin(key,size,digest)
        check(0<=off<=size,'invalid resume offset')
        if off:
            check(existing==(digest if off==size else source.prefix(i,off)),'partial differs')
            skipped+=off
        while off<size:
            guard()
            data=source.read(i,off,min(block,size-off))
            check(0<len(data)<=size-off,'source truncated')
            check(sink.write(off,data)==off+len(data),'offset mismatch')
            off+=len(data)
            report.update(bytes=total+off,resumed=skipped)
        check(sink.finish_file()==digest,'file checksum')
        total+=size
        files+=1
        report.update(files=files,bytes=total,resumed=skipped)
    guard()
    check(source.verify()==tree,'source changed')
    guard()
    check(sink.commit()==tree,'receiver checksum')
    report.update(stage='verified',receipt=dict(verified=True,tree=tree))

def run(args,peer,guard,report):
    deadline=time.monotonic()+args.timeout
    rpc=Proxy(peer,guard,deadline)
    try:
        report.update(stage='transferring',transport='uu-terminal',resumable=True)
        if args.command=='pull':
            n,h=rpc.request('source',args.source)
            data=b''.join(rpc.read(-1,j,min(1536,n-j)) for j in range(0,n,1536))
            check(fs.digest(data)==h,'manifest')
            entries=json.loads(data)
            sink=fs.Sink(args.dest,next(iter(entries)).split('/')[0],summary(entries))
            transfer(rpc,sink,entries,guard,report,1536)
        else:
            source=fs.Source(args.source)
            rpc.request('sink',args.dest,source.path.name,summary(source.entries))
            transfer(source,rpc,source.entries,guard,report,384)
        report['receipt']['path']=str(Path(args.dest)/Path(args.source).name)
    finally:
        if peer.p.isalive():peer.line('end')
