import os,sys,tempfile,unittest,subprocess,json,re,time
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import checkpoint,stream
import bridge
from unittest.mock import patch
from payload import summary
class Local:
    def __init__(self):
        self.p=self
    def stage(self,name,data):self.src=data
    def isalive(self):return self.proc.poll() is None
    def line(self,s):
        if s.startswith('& $ufpy'):
            self.proc=subprocess.Popen([sys.executable,'-I','-u','-c',
                'import zlib,base64,sys;exec(zlib.decompress(base64.b64decode(sys.argv[1])))',self.src],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        else:
            self.proc.stdin.write(s+'\n')
            self.proc.stdin.flush()
            if s=='end':
                self.proc.wait(10)
                self.proc.stdin.close()
                self.proc.stdout.close()
    def wait(self,pattern,timeout,compact=False):
        data=''
        while True:
            line=self.proc.stdout.readline()
            if not line:raise EOFError
            data+=line.strip()
            m=re.search(pattern,data)
            if m:return m
class ResumeTests(unittest.TestCase):
    def test_release_throttle_only_rechecks_status(self):
        dev=dict(id='example',name='lab',online=True,platform='Windows')
        report={'stage':'verified'}
        with patch.object(bridge,'devices',return_value=[dev]),patch.object(bridge,'terminal_present',side_effect=[TimeoutError(),False]) as status,patch.object(bridge,'query') as query,patch('bridge.time.sleep'):
            bridge.release_session('cli',dev,'uuf-aaaaaaaaaaaa-1',report)
            self.assertEqual(status.call_count,2)
            query.assert_not_called()
            self.assertEqual(report,dict(stage='verified',terminal_release='closed'))
    def test_only_retry_after_release(self):
        args=SimpleNamespace(timeout=3600)
        for release,alert,retries in [('closed',False,2),('closed',True,1),('unconfirmed',False,1)]:
            calls=[]
            def run(a,r):
                calls.append(a)
                r.update(terminal_release=release,route={'alert':alert})
                if len(calls)==1:raise EOFError
            with patch.object(bridge,'run',run),patch('bridge.time.sleep'):
                if retries==1:
                    with self.assertRaises(EOFError):bridge.run_resumable(args,{})
                else:bridge.run_resumable(args,{})
                self.assertEqual(len(calls),retries)
    def test_mismatched_prefix_stops(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'a').write_bytes(b'hello')
            (root/'dest').mkdir()
            src=checkpoint.Source(str(root/'a'))
            dest=checkpoint.Sink(str(root/'dest'),'a',summary(src.entries))
            dest.begin('a',5,'')
            dest.write(0,b'NO')
            with self.assertRaisesRegex(ValueError,'partial differs'):
                stream.transfer(src,dest,src.entries,lambda:None,{},4)
            self.assertFalse((root/'dest'/'a').exists())
    def test_roundtrip(self):
        for action in ['pull','push']:
            with self.subTest(action=action),tempfile.TemporaryDirectory() as td:
                src=Path(td)/"中文 $ & '"
                src.mkdir()
                (src/'empty').mkdir()
                (src/'zero').touch()
                data=os.urandom(12000)
                (src/'x').write_bytes(data)
                dest=Path(td)/'receive'
                dest.mkdir()
                s=checkpoint.Source(str(src))
                r=checkpoint.Sink(str(dest),src.name,summary(s.entries))
                r.begin(src.name+'/',0,None)
                r.begin(src.name+'/x',len(data),s.entries[src.name+'/x'][2])
                r.write(0,data[:2345])
                report={}
                args=SimpleNamespace(command=action,source=str(src),dest=str(dest),timeout=30)
                stream.run(args,Local(),lambda:None,report)
                self.assertEqual(report['resumed'],2345)
                self.assertTrue(report['receipt']['verified'])
                self.assertEqual((dest/src.name/'x').read_bytes(),data)
                self.assertTrue((dest/src.name/'empty').is_dir())
                with self.assertRaises(ValueError):checkpoint.Sink(str(dest),src.name,summary(s.entries))
    def test_replay(self):
        with tempfile.TemporaryDirectory() as td:
            r=checkpoint.Sink(td,'x','test')
            with self.assertRaises(ValueError):r.begin('x/../escape',1,'')
            r.begin('x',5,'bad')
            r.write(0,b'hello')
            r.write(0,b'hello')
            with self.assertRaises(ValueError):r.write(0,b'world')
            with self.assertRaises(ValueError):r.finish_file()
