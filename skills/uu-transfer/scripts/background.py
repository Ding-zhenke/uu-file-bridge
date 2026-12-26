"""Manage one dedicated transfer window without global desktop input."""
import contextlib,json,os,subprocess,threading,re
from pathlib import Path

@contextlib.contextmanager
def hold_existing(shell,device,report):
    # Only hold a verified idle panel. EOF releases the style even if our parent exits.
    cmd=[shell,'-NoLogo','-NonInteractive','-NoProfile','-File',str(Path(__file__).with_name('read.ps1')),
         '-device',device,'-RestorePanel','-HoldExisting']
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as p:
        alarm=threading.Timer(30,p.kill)
        try:
            alarm.start()
            status=p.stdout.readline().strip()
            alarm.cancel()
            if status==b'NONE':
                p.communicate(timeout=8)
                if p.returncode:raise RuntimeError('UU panel lookup failed')
                yield None
                return
            match=re.fullmatch(rb'HELD ([1-9][0-9]*)',status)
            if not match:raise RuntimeError('Existing UU file panel unavailable or busy')
            report['panel_guard']='held'
            try:
                yield int(match[1])
            finally:
                # Collect the guard result even when preparation rolled back.
                report['panel_guard']='unconfirmed'
                try:
                    out,_=p.communicate(input=b'END\n',timeout=12)
                except (OSError,subprocess.TimeoutExpired):
                    events=None
                else:
                    events=re.fullmatch(rb'EVENTS ([0-9]+)',out.strip())
                    if events:
                        report['session_panel_activations']=int(events[1])
                        report['panel_guard']='released'
            if p.returncode or not events or int(events[1]):
                raise RuntimeError('UU file panel changed or activated. Check receipt before retrying.')
        finally:
            alarm.cancel()
            if p.poll() is None:
                try:p.communicate(timeout=12)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.communicate()


def send(shell,device,guard,remote_check,report,timeout,**task):
    env=os.environ.copy()
    env['UU_BRIDGE_TASK']=json.dumps(dict(device=device,timeout=timeout,**task))
    script=Path(__file__).with_name('background.ps1')
    report['panel_release']='unconfirmed'
    with subprocess.Popen([shell,'-NoLogo','-NonInteractive','-NoProfile','-File',str(script)],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW,env=env) as p:
        alarm=threading.Timer(85,p.kill)
        err=b''
        try:
            alarm.start()
            ready=p.stdout.readline().strip()
            alarm.cancel()
            if ready!=('READY '+task['job']).encode():
                _,err=p.communicate(timeout=10)
                detail=re.search(rb'(?m)^PANEL_REASON=([^\r\n]+)',err)
                if detail:raise RuntimeError(detail[1].decode('utf8','replace'))
                raise RuntimeError('UU panel unavailable. Check existing panels and background device visibility.')
            remote_check()
            guard.poll()
            guard.ensure()
            report['submitted']=True
            out,err=p.communicate(input=b'SEND\n',timeout=timeout+22)
            if p.returncode:raise RuntimeError('UU transfer not confirmed. Check the queue before retrying.')
            res=json.loads(out.decode('utf-8-sig'))
            report['panel']=res
            return res
        finally:
            alarm.cancel()
            # EOF rejects an unapproved send while allowing the child's finally to run.
            if p.poll() is None:
                try:_,err=p.communicate(timeout=12)
                except subprocess.TimeoutExpired:
                    p.kill()
                    _,err=p.communicate()
            marker=re.search(rb'(?m)^PANEL_RELEASE=([a-z-]+)\r?$',err)
            if marker:report['panel_release']=marker[1].decode()
            activations=re.search(rb'(?m)^UU_ACTIVATIONS=(\d+)\r?$',err)
            if activations:report['uu_activation_events']=int(activations[1])
