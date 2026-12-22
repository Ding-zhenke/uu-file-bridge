"""Use window-local messages only. Requires the matching UU panel already open in the background."""
import json,os,subprocess,threading
from pathlib import Path

def send(shell,device,guard,remote_check,report,timeout,**task):
    env=os.environ.copy()
    env['UU_BRIDGE_TASK']=json.dumps(dict(device=device,timeout=timeout,**task))
    script=Path(__file__).with_name('background.ps1')
    with subprocess.Popen([shell,'-NoLogo','-NonInteractive','-NoProfile','-File',str(script)],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW,env=env) as p:
        alarm=threading.Timer(55,p.kill)
        try:
            alarm.start()
            ready=p.stdout.readline().strip()
            alarm.cancel()
            if ready!=('READY '+task['job']).encode():
                if ready:raise RuntimeError('unexpected handshake')
                raise RuntimeError(p.stderr.read().decode('utf8','replace')[-850:] or 'panel check failed')
            remote_check()
            guard.poll()
            guard.ensure()
            report['submitted']=True
            out,err=p.communicate(input=b'SEND\n',timeout=timeout+12)
            if p.returncode:raise RuntimeError(err.decode('utf8','replace')[-850:] or 'check UU queue')
            res=json.loads(out.decode('utf-8-sig'))
            report['panel']=res
            return res
        finally:
            alarm.cancel()
            if p.poll() is None:p.kill()
