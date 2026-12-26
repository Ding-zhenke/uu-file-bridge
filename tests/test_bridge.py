import os, sys, shutil, tempfile, unittest, uuid, zipfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/uu-file-bridge/skills/uu-transfer/scripts'))
import payload as p
import bridge as b
import direct

class Suite(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.dest=self.root/'receive'
        self.dest.mkdir()
        self.src=self.root/'项目 测试'
        self.src.mkdir()
        (self.src/'empty').mkdir()
        (self.src/'测试 1.dat').write_bytes(os.urandom(10000))
        (self.src/"zero's.bin").touch()
        self.job=uuid.uuid4().hex
        self.result={'job':self.job}
        mock=patch.object(p.tempfile,'gettempdir',return_value=str(self.root))
        mock.start()
        self.addCleanup(mock.stop)

    def ui(self,source,receive,direction,job):
        self.assertEqual(job,self.job)
        files=list(Path(source).iterdir())
        self.assertEqual(len(files),1)
        shutil.copyfile(files[0],Path(receive)/files[0].name)
        return {'job':job,'state':'4','seconds':.1}

    def move(self,direction,src,ui=None):
        b.transfer(direction,str(src),str(self.dest),p.operate,ui or self.ui,self.result)
        final=self.dest/src.name
        self.assertEqual(self.result['stage'],'verified')
        self.assertEqual(self.result['cleanup_errors'],[])
        self.assertEqual(p.summary(p.manifest(src)),p.summary(p.manifest(final)))

    def test_push_folder(self):self.move('push',self.src)
    def test_confirm_never_redelivers(self):
        def remote(action,job,**kw):
            result=p.operate(action,job,**kw)
            if action=='deliver':
                self.assertEqual(p.operate('confirm',job,**kw),result)
                changed=self.dest/self.src.name/'测试 1.dat'
                changed.write_bytes(b'changed')
                with self.assertRaises(ValueError):p.operate('confirm',job,**kw)
                self.assertEqual(changed.read_bytes(),b'changed')
            return result
        b.transfer('push',str(self.src),str(self.dest),remote,self.ui,self.result)
        self.assertFalse(self.result['cleanup_errors'])
    def test_pull_folder(self):self.move('pull',self.src)
    def test_pull_empty_file(self):self.move('pull',self.src/"zero's.bin")
    def test_push_file(self):self.move('push',self.src/'测试 1.dat')
    def test_reserved(self):
        for s in ('..','..\\bad','C:ads','a/b','test.','NUL'):
            with self.assertRaises(ValueError):p.part(s)
    def test_collision(self):
        final=self.dest/self.src.name
        final.write_text('old')
        with self.assertRaises(ValueError):self.move('pull',self.src)
        self.assertEqual(final.read_text(),'old')
    def test_failed_queue(self):
        with self.assertRaises(ValueError):self.move('push',self.src,lambda **kw:{'job':self.job,'state':'1'})
        self.assertFalse(any(self.dest.iterdir()))
    def test_malicious_zip(self):
        meta=p.operate('reserve',self.job,dest=str(self.dest),name='folder')
        z=Path(meta['stage'])/('uuf-'+self.job+'.zip')
        with zipfile.ZipFile(z,'x') as a:a.writestr('folder/../../bad','x')
        with self.assertRaises(ValueError):p.operate('deliver',self.job,dest=str(self.dest),name='folder',sha=p.sha(z),size=z.stat().st_size,content='0')
        self.assertFalse(any(self.dest.iterdir()))
    def test_corruption(self):
        def damage(**kw):
            r=self.ui(**kw)
            next(Path(kw['receive']).iterdir()).write_bytes(b'bad')
            return r
        with self.assertRaises(ValueError):self.move('pull',self.src,damage)
        self.assertFalse(any(self.dest.iterdir()))
        self.assertTrue(self.result['cleanup_errors'])
    def test_device(self):
        d=dict(name='计算机1',id='testA',online=True,platform='Windows')
        self.assertEqual(d,b.resolve([d],'Lab',{'lab':'testA'}))
        self.assertEqual(d,b.resolve([d],'testA'))
        for rows,key in (([d],'计算机'),([d,dict(d,id='testB')],'testA'),([dict(d,online=False)],'testA')):
            with self.assertRaises(ValueError):b.resolve(rows,key)
    def test_proxy(self):
        with patch.dict(os.environ,{'https_proxy':'abc','ALL_PROXY':'foo','no_proxy':'bar'}):
            direct.direct_env()
            self.assertEqual(os.environ['NO_PROXY'],'*')
            self.assertFalse('https_proxy' in os.environ or 'ALL_PROXY' in os.environ)
    def test_sticky_alert(self):
        guard=direct.DirectGuard()
        with patch('direct.audit',side_effect=[RuntimeError('proxy'),{}]):
            guard.poll()
            guard.poll()
            with self.assertRaises(RuntimeError):guard.ensure()
    def test_block_before_uu(self):
        from argparse import Namespace
        with patch.dict(os.environ),patch('direct.system_check'),patch('direct.audit',side_effect=RuntimeError('proxy')),patch('bridge.cli_path') as cli:
            with self.assertRaises(RuntimeError):b.run(Namespace(command='push'),{})
            cli.assert_not_called()
