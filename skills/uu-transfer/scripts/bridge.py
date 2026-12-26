"""Codex UU File Bridge. Native background transfer with explicit terminal mode."""
import argparse, contextlib, json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path
from payload import operate, check
from terminal import Remote
from direct import DirectGuard, direct_env

HERE=Path(__file__).resolve().parent


def powershell():
    return shutil.which('pwsh.exe') or shutil.which('powershell.exe') or 'powershell.exe'


def cli_path():
    # Trust only the signed pair belonging to the single current desktop client.
    script=r"""
    $ErrorActionPreference='Stop'
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    $session=(Get-Process -Id $PID).SessionId
    $apps=@(Get-Process -Name GameViewer | Where-Object {$_.SessionId -eq $session})
    if ($apps.Count -ne 1 -or !$apps[0].Path) {exit 2}
    $app=$apps[0].Path
    $cli=Join-Path (Split-Path -Parent $app) 'uuyc-cli.exe'
    foreach($f in $app,$cli){
        $sig=Get-AuthenticodeSignature -LiteralPath $f
        if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'NetEase (Hangzhou) Network Co., Ltd'){exit 3}
    }
    [Console]::WriteLine($cli)
    """
    result=subprocess.run([powershell(),'-NoProfile','-NonInteractive','-Command',script],
                          capture_output=True,timeout=40)
    path=Path(result.stdout.decode('utf8').strip())
    check(result.returncode==0 and path.is_absolute() and path.is_file()
          and path.name.lower()=='uuyc-cli.exe','Open one official signed UU desktop client in this session')
    return str(path)


def query(cli,*args):
    try:
        limit=65 if args[0]=='term' and args[-1]=='ls' else 30
        result=subprocess.run([cli,*args,'--json'],capture_output=True,timeout=limit)
    except subprocess.TimeoutExpired:
        raise TimeoutError('UU desktop request timed out') from None
    if result.returncode==127 and args[0]=='term':
        raise RuntimeError('UU terminal unavailable. Check whether remote control is active.')
    if result.returncode and args[0]=='term':
        if result.returncode==105 or re.search(rb'"code"\s*:\s*105',result.stdout):
            raise TimeoutError('UU 105: terminal connection failed or throttled. Allow a cooldown before retrying.')
    check(result.returncode==0,'UU desktop request failed. Check login and permissions.')
    reply=json.loads(result.stdout)
    check(reply.get('success') is True and isinstance(reply.get('data'),dict),'UU request rejected')
    return reply['data']


def logged_in(cli):
    check(query(cli,'status').get('isLoggedIn') is True,'Log in to the UU desktop client first')


def devices(cli):
    logged_in(cli)
    data=query(cli,'device','list')
    items=data['items']
    check(isinstance(items,list) and data['total']==len(items),'Incomplete device list')
    rows=[dict(name=d['deviceName'],id=d['deviceId'],online=d['isOnline'],platform=d['platform'])
          for d in items]
    check(all(isinstance(d['name'],str) and d['name'].strip()
              and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}',d['id'])
              and isinstance(d['online'],bool) and isinstance(d['platform'],str) for d in rows)
          and len({d['id'].casefold() for d in rows})==len(rows),'Invalid or duplicate device identity')
    return rows


def resolve(rows,key,aliases=None):
    key=key.strip().casefold()
    check(key,'Empty device')
    aliases={a.casefold():v for a,v in (aliases or {}).items()}
    direct=[d for d in rows if key in (d['id'].casefold(),d['name'].casefold())]
    if key in aliases:
        check(not direct,'Alias shadows real device')
        direct=[d for d in rows if d['id']==aliases[key]]
    check(len(direct)==1,'Unknown or ambiguous device. Check the current UU device list.')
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
    if args.command in ('route-check','local-policy'):
        import route_check
        if args.command=='local-policy':
            return route_check.manage(args.action,report,args.confirm_install)
        return route_check.run(args,report)
    report['route']={'policy':'direct-only','alert':True}
    import direct
    with contextlib.ExitStack() as stack:
        try:
            direct.system_check()
        except direct.ManualProxy:
            import route_check
            report['local_isolation']={}
            cli,guard=stack.enter_context(route_check.guarded_client(report['local_isolation'],False,verify=True))
        else:
            guard=stack.enter_context(DirectGuard())
            cli=cli_path()
        try:
            guard.poll()
            guard.ensure()
            if args.command=='doctor':
                import winpty
                logged_in(cli)
                report.update(logged_in=True,terminal_available=True)
            else:
                _dispatch(args,report,cli,guard)
            guard.poll()
            guard.ensure()
        finally:
            report['route']=dict(guard.report,policy='direct-only',samples=guard.count,alert=bool(guard.error))


def terminal_present(cli,device_id,name):
    data=query(cli,'term','-d',device_id,'ls')
    items=data.get('items',data.get('sessions'))
    check(isinstance(items,list) and data.get('total',len(items))==len(items),
          'Cannot verify UU terminal list')
    def includes(value):
        if isinstance(value,dict):return any(includes(v) for v in value.values())
        if isinstance(value,list):return any(includes(v) for v in value)
        return value==name
    return includes(items)


def release_session(cli,device,name,report,guard=None):
    report['terminal_release']='unconfirmed'
    check(re.fullmatch(r'uuf-[0-9a-f]{12}-[12]',name),'Invalid job session')
    def present():
        for attempt in range(3):
            if guard:guard.ensure()
            check(resolve(devices(cli),device['id'])==device,'Device changed before release check')
            try:return terminal_present(cli,device['id'],name)
            except TimeoutError:
                if attempt==2:raise
                time.sleep(30*(attempt+1))
    if present():
        if guard:guard.ensure()
        query(cli,'term','-d',device['id'],'kill',name)
        check(not present(),'UU terminal still present')
    report['terminal_release']='closed'


def _connect(stack,cli,device,job,guard,report):
    # The terminal handshake has no file operations. Never replay a submitted job.
    for attempt in (1,2):
        guard.ensure()
        report['connection_attempts']=attempt
        name='uuf-'+job[:12]+'-'+str(attempt)
        check(resolve(devices(cli),device['id'])==device,'Device changed before connection')
        check(not terminal_present(cli,device['id'],name),'Existing session name collision')
        guard.ensure()
        with contextlib.ExitStack() as attempt_stack:
            report['terminal_release']='unconfirmed'
            attempt_stack.callback(release_session,cli,device,name,report,guard)
            try:
                peer=Remote(cli,device['id'],name)
                peer.check_peer=report.get('check_peer',False)
                peer.resumable=report.get('resumable',False)
                result=attempt_stack.enter_context(peer)
            except (EOFError,TimeoutError):
                if attempt==2:raise
            else:
                stack.enter_context(attempt_stack.pop_all())
                return result
        time.sleep(1)


def _dispatch(args,report,cli,guard):
    rows=devices(cli)
    guard.ensure()
    if args.command=='devices':
        report.update(devices=[{k:d[k] for k in ('name','online','platform')} for d in rows])
        return
    aliasfile=Path(os.environ['LOCALAPPDATA'])/'UUFileBridge'/'aliases.json'
    aliases=json.loads(aliasfile.read_text(encoding='utf-8-sig')) if aliasfile.exists() else {}
    d=resolve(rows,args.device,aliases)
    if getattr(args,'resume',False):
        check(getattr(args,'pinned_device',d['id'])==d['id'],'Device identity changed')
        args.pinned_device=d['id']
    report.update(direction=args.command)
    if args.command=='plan':
        report.update(online=True,platform=d['platform'])
        return
    job=uuid.uuid4().hex
    report.update(job=job,stage='connecting',disconnected=False,check_peer=args.check_peer)
    from wire import wire,peer_watch
    fast=getattr(args,'native_background',True)
    report.update(transport='uu-native-background' if fast else 'uu-terminal',resumable=args.resume)
    with exclusive(),contextlib.ExitStack() as stack:
        bound=args.panel_hwnd
        if fast and args.restore_panel and not bound:
            import background
            bound=stack.enter_context(background.hold_existing(powershell(),d['name'],report))
        peer=_connect(stack,cli,d,job,guard,report)
        guard.ensure()
        remote_check=stack.enter_context(peer_watch(peer,job,report,args.timeout)) if args.check_peer else guard.ensure
        def receipt_retry(action,attempt):
            guard.ensure()
            remote_check()
            check(not report.get('submitted'),'Already submitted')
            report.update(preparation_receipt_retries=attempt,preparation_action=action)
        peer.on_receipt_retry=receipt_retry
        def send(**kwargs):
            guard.poll()
            guard.ensure()
            remote_check()
            check(resolve(devices(cli),d['id'])==d,'Device changed before submission')
            guard.ensure()
            if fast:
                import background
                def authorize():
                    check(resolve(devices(cli),d['id'])==d,'Device changed while preparing the panel')
                    remote_check()
                result=background.send(powershell(),d['name'],guard,authorize,report,args.timeout,
                                       panelHandle=bound,restorePanel=args.restore_panel,
                                       preserve=bool(args.panel_hwnd or args.restore_panel),**kwargs)
            else:
                result=wire(peer,guard,args.timeout,**kwargs)
            guard.poll()
            guard.ensure()
            remote_check()
            return result
        try:
            guard.ensure()
            def guarded_call(action,*a,**kw):
                if action!='clean':
                    guard.ensure()
                    remote_check()
                try:return peer.call(action,*a,**kw)
                except TimeoutError:
                    # clean is idempotent and checks the job path and archive hash.
                    if action!='clean':raise
                    guard.ensure()
                    report['cleanup_rechecked']=True
                    return peer.call(action,*a,**kw)
            if args.resume:
                import stream
                check(resolve(devices(cli),d['id'])==d,'Device changed before submission')
                stream.run(args,peer,guard.ensure,report)
                report['cleanup_errors']=[]
            else:
                transfer(args.command,args.source,args.dest,guarded_call,send,report)
            remote_check()
            check(not report['cleanup_errors'],'Staging cleanup incomplete')
            if fast:
                expected='preserved' if args.restore_panel or report.get('panel',{}).get('panelAction')=='bound' else 'closed'
                check(report.get('panel_release')==expected,'Check the dedicated UU panel')
        finally:
            guard.poll()
            report['route']=dict(guard.report,samples=guard.count,alert=bool(guard.error))
        guard.ensure()
    check(report.get('terminal_release')=='closed','Check the UU terminal session')
    if args.check_peer:check(report.get('peer_monitor_closed') is True,'Check the remote monitor')
    report['disconnected']=True


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest='command',required=True)
    commands.add_parser('doctor')
    commands.add_parser('devices')
    policy=commands.add_parser('local-policy',help='One-time local setup from an administrator shell')
    policy.add_argument('action',choices=('install','remove'))
    policy.add_argument('--confirm-install',action='store_true',help='Request one Windows prompt for installation only')
    diag=commands.add_parser('route-check',help='Check local UU isolation prerequisites without activating any filter')
    diag.add_argument('--activate',action='store_true',help='Request temporary local WFP rules (Windows UAC)')
    diag.add_argument('--device',help='Exact online Windows device to verify with --activate')
    diag.add_argument('--peer',action='store_true',help='Include an authorized read-only remote check with --activate')
    for name in ('plan','push','pull'):
        sub=commands.add_parser(name)
        sub.add_argument('--device',required=True)
        if name!='plan':
            sub.add_argument('--check-peer',action='store_true',help='Also require a verified direct remote route')
            sub.add_argument('--resume',action='store_true',help='Continue verified files and partial offsets via --terminal')
            sub.add_argument('--restore-panel',action='store_true',help='Reuse the dedicated panel, keep it open, and allow minimized UU home')
            sub.add_argument('--panel-hwnd',type=int,help='Bind only this explicitly authorized UU file panel and leave it open')
            mode=sub.add_mutually_exclusive_group()
            mode.add_argument('--native-background',action='store_true',default=True,
                              help='Open a dedicated UU transfer panel in the background (default)')
            mode.add_argument('--terminal',dest='native_background',action='store_false',
                              help='Use the slower UU terminal only, without accessing any windows')
            sub.add_argument('--source',required=True,help='Absolute path to a file or folder')
            sub.add_argument('--dest',required=True,help='Existing receiving directory')
            sub.add_argument('--timeout',type=int,default=3600)
    return p


def run_resumable(args,report):
    deadline=time.monotonic()+args.timeout
    for attempt in range(5):
        remaining=int(deadline-time.monotonic())
        if remaining<=0:raise TimeoutError('transfer timeout')
        args.timeout=remaining
        report.clear()
        report.update(attempt=attempt+1)
        try:
            return run(args,report)
        except (EOFError,TimeoutError) as exc:
            delay=60*(attempt+1)
            if (attempt==4 or time.monotonic()+delay>=deadline
                or report.get('route',{}).get('alert',True)
                or report.get('terminal_release')=='unconfirmed'
                or report.get('stage')=='verified'
                or report.get('local_isolation',{}).get('verifier_closed') is False):
                raise
            print(f'UU {type(exc).__name__}, retry in {delay}s. Verified data retained.',file=sys.stderr,flush=True)
            time.sleep(delay)

def main():
    args=parser().parse_args()
    if getattr(args,'restore_panel',False) and not args.native_background:
        parser().error('--restore-panel requires native mode')
    if getattr(args,'panel_hwnd',None) is not None and (not args.native_background or args.panel_hwnd<=0):
        parser().error('--panel-hwnd requires a positive handle and native mode')
    if getattr(args,'resume',False) and (args.native_background or args.check_peer):
        parser().error('--resume requires --terminal and does not support --check-peer')
    report={}
    try:
        check(10<=getattr(args,'timeout',30)<=86400,'timeout outside 10..86400')
        if getattr(args,'resume',False):run_resumable(args,report)
        else:run(args,report)
        report['ok']=True
    except Exception as e:
        report.update(ok=False,error=str(e))
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report['ok'] else 1


if __name__=='__main__':
    sys.exit(main())
