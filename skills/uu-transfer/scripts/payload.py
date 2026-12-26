"""Fixed filesystem operations used locally and in the temporary UU terminal."""
import hashlib
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PureWindowsPath


def check(ok, message):
    if not ok:
        raise ValueError(message)


def part(name):
    check(name and name not in ('.','..') and name.rstrip(' .') == name
          and not re.search(r'[\\/:*?"<>|\x00-\x1f]',name)
          and not (os.path.isreserved(name) if hasattr(os.path,'isreserved') else PureWindowsPath(name).is_reserved()), 'invalid Windows name')
    return name


def plain(path):
    st=path.lstat()
    check(not (getattr(st,'st_file_attributes',0) & 1024)
          and (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)), 'link or special file')
    return st


def absolute(text):
    p=Path(text)
    check(p.is_absolute() and (os.name!='nt' or re.fullmatch('[A-Za-z]:',p.drive)), 'local absolute path required')
    for component in p.parts[1:]:
        part(component)
    for ancestor in reversed([p,*p.parents]):
        if ancestor!=Path(p.anchor):
            if not os.path.lexists(ancestor):
                break
            plain(ancestor)
    return p


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(1024*1024),b''):
            h.update(buf)
    return h.hexdigest()


def manifest(root):
    entries={}
    def visit(p):
        s=plain(p)
        key=p.relative_to(root.parent).as_posix()
        part(p.name)
        if stat.S_ISDIR(s.st_mode):
            entries[key+'/']=None
            for child in sorted(p.iterdir()):
                visit(child)
        else:
            entries[key]=(s.st_size,s.st_mtime_ns,sha(p))
    visit(root)
    return entries


def summary(items):
    h=hashlib.sha256()
    for name,val in sorted(items.items()):
        h.update(name.encode('utf8')+b'\0'+(val[2].encode() if val else b'')+b'\0')
    return h.hexdigest()


def work(job,role):
    check(re.fullmatch('[0-9a-f]{32}',job) and role in ('in','out'),'invalid job')
    return Path(tempfile.gettempdir())/('uuf-'+role+'-'+job)


def operate(action,job,**k):
    wire='uuf-'+job+'.zip'
    if action=='pack':
        src=absolute(k['source'])
        check(src.name and src.exists(),'source absent or root')
        stage=work(job,'out')
        check(src not in stage.parents,'source contains staging directory')
        entries=manifest(src)
        stage.mkdir()
        z=stage/wire
        try:
            with zipfile.ZipFile(z,'x',zipfile.ZIP_STORED,allowZip64=True,strict_timestamps=False) as archive:
                for name,val in entries.items():
                    if val is None:
                        archive.writestr(name,b'')
                    else:
                        p=src.parent/name
                        s=plain(p)
                        check((s.st_size,s.st_mtime_ns)==val[:2],'source changed')
                        archive.write(p,name)
            return dict(stage=str(stage),name=src.name,files=sum(v is not None for v in entries.values()),
                        dirs=sum(v is None for v in entries.values()),content=summary(entries),
                        size=z.stat().st_size,sha=sha(z))
        except Exception:
            if z.exists():z.unlink()
            stage.rmdir()
            raise
    if action=='clean':
        stage=work(job,k['role'])
        if not os.path.lexists(stage):return True
        plain(stage)
        z=stage/wire
        if os.path.lexists(z):
            plain(z)
            check(sha(z)==k['sha'],'unexpected temporary data')
            z.unlink()
        stage.rmdir()
        return not stage.exists()
    check(action in ('reserve','deliver','confirm'),'unknown operation')
    dest=absolute(k['dest'])
    target=dest/part(k['name'])
    check(dest.is_dir(),'destination must be an existing directory')
    stage=work(job,'in')
    if action=='confirm':
        # A lost reply must never repeat a rename, extraction or send.
        plain(stage)
        z=stage/wire
        check(plain(z).st_size==k['size'] and sha(z)==k['sha'],'archive size or hash mismatch')
        check(os.path.lexists(target) and summary(manifest(target))==k['content'],
              'delivered content verification failed')
        return dict(path=str(target),verified=True,sha256=k['sha'],tree=k['content'])
    check(not os.path.lexists(target),'destination already exists')
    if action=='reserve':
        stage.mkdir()
        return dict(stage=str(stage),target=str(target))
    plain(stage)
    z=stage/wire
    check(plain(z).st_size==k['size'] and sha(z)==k['sha'],'archive size or hash mismatch')
    tmp=dest/('.uuf-'+job)
    tmp.mkdir()
    try:
        with zipfile.ZipFile(z) as archive:
            used=set()
            for item in archive.infolist():
                names=[part(n) for n in item.filename.removesuffix('/').split('/')]
                key='/'.join(names).casefold()
                check(names[0]==target.name and key not in used and item.compress_type==0
                      and not stat.S_ISLNK(item.external_attr>>16),'invalid archive member')
                used.add(key)
                p=tmp.joinpath(*names)
                if item.is_dir():
                    p.mkdir(parents=True,exist_ok=True)
                else:
                    p.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(item) as f,p.open('xb') as g:
                        shutil.copyfileobj(f,g,1024*1024)
        staged=tmp/target.name
        check(summary(manifest(staged))==k['content'],'content verification failed')
        check(not os.path.lexists(target),'destination changed')
        staged.rename(target)  # Windows rename refuses an existing target.
        return dict(path=str(target),verified=True,sha256=k['sha'],tree=k['content'])
    finally:
        shutil.rmtree(tmp)
