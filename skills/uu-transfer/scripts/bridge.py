"""Codex UU File Bridge. Native background transfer with explicit terminal mode."""
import argparse, contextlib, json, os, shutil, subprocess, sys, time, uuid
from pathlib import Path
from payload import operate, check
from terminal import Remote
from direct import DirectGuard, direct_env, audit

HERE=Path(__file__).resolve().parent


def powershell():
    return shutil.which('pwsh.exe') or shutil.which('powershell.exe') or 'powershell.exe'


def cli_path(explicit=None):
    p=explicit or os.getenv('UU_BRIDGE_CLI')
    if not p:
        result=subprocess.run([powershell(),'-NoProfile','-Command',
          "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);(Get-Process -Name GameViewer -ErrorAction SilentlyContinue | Select-Object -First 1).Path"],
          stdout=subprocess.PIPE,timeout=15)
        app=result.stdout.decode('utf8').strip()
        if app:
            path=Path(app).with_name('uuyc-cli.exe')
            if path.is_file():p=str(path)
    p=p or shutil.which('uuyc-cli.exe')
    check(p and Path(p).is_file() and Path(p).name.lower()=='uuyc-cli.exe','Start UU or set UU_BRIDGE_CLI')
    return str(Path(p).resolve())


def devices(cli):
    data=json.loads(subprocess.check_output([cli,'device','list','--json'],timeout=30))
    return [dict(name=d['deviceName'],id=d['deviceId'],online=d['isOnline'],platform=d['platform'])
            for d in data['data']['items']]


def resolve(rows,key,aliases=None):
    key=key.strip().casefold()
    check(key,'Empty device')
    aliases={a.casefold():v for a,v in (aliases or {}).items()}
    direct=[d for d in rows if key in (d['id'].casefold(),d['name'].casefold())]
    if key in aliases:
        check(not direct,'Alias shadows real device')
        direct=[d for d in rows if d['id']==aliases[key]]
    check(len(direct)==1,'Unknown or ambiguous device. Use devices to check names and IDs.')
    d=direct[0]
    check(d['online'] and d['platform'].lower()=='windows','Expected an online Windows device')
    check(sum(x['name'].casefold()==d['name'].casefold() for x in rows)==1,
          'UU panel cannot distinguish duplicate names. Rename one device.')
    return d


@contextlib.contextmanager
def exclusive():
    import msvcrt
    root=Path(os.environ['LOCALAPPDATA'])/'UUFileBridge'
    root.mkdir(exist_ok=True)
    with (root/'native.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        yield


def transfer(direction,src,dest,remote,ui,record):
    job=record['job']
    source,receiver=(operate,remote) if direction=='push' else (remote,operate)
    staged=[]
    packed={}
    try:
        packed=source('pack',job,source=src)
        staged.append((source,'out'))
        meta={k:packed[k] for k in ('name','content','size','sha')}
        arrival=receiver('reserve',job,dest=dest,name=meta['name'])
        staged.append((receiver,'in'))
        record.update(stage='prepared',wire_bytes=meta['size'],files=packed['files'],dirs=packed['dirs'],
                      destination=arrival['target'])
        ui_args=dict(source=packed['stage'],receive=arrival['stage'],direction=direction,job=job)
        record.update(stage='transport')
        status=ui(**ui_args)
        check(status['job']==job and status['state'] in ('4','verified-wire'),'UU task unconfirmed')
        record.update(stage='verifying',seconds=status['seconds'])
        receipt=receiver('deliver',job,dest=dest,**meta)
        check(receipt.get('verified') and receipt['tree']==meta['content'] and receipt['sha256']==meta['sha'],
              'verification failed')
        record.update(stage='verified',receipt=receipt)
    finally:
        errors=[]
        for fn,role in reversed(staged):
            try:
                check(fn('clean',job,role=role,sha=packed['sha']),'staging not removed')
            except Exception as e:
                errors.append(dict(role=role,error=str(e)))
        record['cleanup_errors']=errors


def run(args,report):
    direct_env()
    logs=getattr(args,'allow_uu_logs',False)
    if logs:
        from logged_route import Watch
        pre=Watch()
        pre.poll()
        pre.ensure()
        report['route']=pre.report
    else:
        report['route']=audit()
    cli=cli_path(args.cli)
    if args.command=='doctor':
        import winpty
        report.update(cli=cli,terminal_available=True)
        return
    with (pre if logs else DirectGuard()) as guard:
        _dispatch(args,report,cli,guard,logs)
        guard.ensure()


def _connect(stack,cli,device_id,job,guard,logs,report):
    # The terminal handshake has no file operations. Never replay a submitted job.
    for attempt in (1,2):
        guard.ensure()
        report['connection_attempts']=attempt
        peer=Remote(cli,device_id,'uuf-'+job[:12]+'-'+str(attempt))
        peer.monitor_logs=logs
        try:
            return stack.enter_context(peer)
        except (EOFError,TimeoutError):
            if attempt==2:raise
            time.sleep(1)


def _dispatch(args,report,cli,guard,logs):
    rows=devices(cli)
    guard.ensure()
    if args.command=='devices':
        report.update(devices=rows)
        return
    aliasfile=Path(os.environ['LOCALAPPDATA'])/'UUFileBridge'/'aliases.json'
    aliases=json.loads(aliasfile.read_text(encoding='utf-8-sig')) if aliasfile.exists() else {}
    d=resolve(rows,args.device,aliases)
    report.update(device=d['name'],direction=args.command)
    if args.command=='plan':
        report.update(online=True,platform=d['platform'])
        return
    job=uuid.uuid4().hex
    report.update(job=job,stage='connecting')
    from wire import wire,peer_watch
    fast=getattr(args,'native_background',True)
    report.update(transport='uu-native-background' if fast else 'uu-terminal',allow_uu_logs=logs)
    with exclusive(),contextlib.ExitStack() as stack:
        peer=_connect(stack,cli,d['id'],job,guard,logs,report)
        guard.ensure()
        remote_check=stack.enter_context(peer_watch(peer,logs,job,report))
        def send(**kwargs):
            guard.poll()
            guard.ensure()
            remote_check()
            if fast:
                import background
                check(resolve(devices(cli),d['id'])==d,'Device changed')
                return background.send(powershell(),d['name'],guard,remote_check,report,args.timeout,**kwargs)
            return wire(peer,guard,args.timeout,**kwargs)
        try:
            guard.ensure()
            remote_check()
            transfer(args.command,args.source,args.dest,peer.call,send,report)
            remote_check()
        finally:
            guard.poll()
            report['route']=dict(guard.report,samples=guard.count,alert=bool(guard.error))
        guard.ensure()


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--allow-uu-logs',action='store_true',help='Monitor both TYTY endpoints, allow only two NetEase reporting hosts')
    p.add_argument('--cli',help='Full path to uuyc-cli.exe')
    commands=p.add_subparsers(dest='command',required=True)
    commands.add_parser('doctor')
    commands.add_parser('devices')
    for name in ('plan','push','pull'):
        sub=commands.add_parser(name)
        sub.add_argument('--device',required=True)
        if name!='plan':
            mode=sub.add_mutually_exclusive_group()
            mode.add_argument('--native-background',action='store_true',default=True,
                              help='Open or reuse the matching UU transfer panel in the background (default)')
            mode.add_argument('--terminal',dest='native_background',action='store_false',
                              help='Use the slower UU terminal only, without accessing any windows')
            sub.add_argument('--source',required=True,help='Absolute path to a file or folder')
            sub.add_argument('--dest',required=True,help='Existing receiving directory')
            sub.add_argument('--timeout',type=int,default=3600)
    return p


def main():
    args=parser().parse_args()
    report={}
    try:
        check(10<=getattr(args,'timeout',30)<=86400,'timeout outside 10..86400')
        run(args,report)
        report['ok']=True
    except Exception as e:
        report.update(ok=False,error=str(e))
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report['ok'] else 1


if __name__=='__main__':
    sys.exit(main())
