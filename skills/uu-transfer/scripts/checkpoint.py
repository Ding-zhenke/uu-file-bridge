"""Filesystem side of resumable transfers. No archives, symlinks or replacements."""
import json
import base64
import hashlib
import os
from pathlib import Path
if __name__ != '__main__':
    from payload import absolute, check, manifest, part, plain, sha, summary

def digest(data):
    return hashlib.sha256(data).hexdigest()

class Source:
    def __init__(self, path):
        self.path = absolute(path)
        check(self.path.name and self.path.exists(), 'source missing')
        self.entries = manifest(self.path)
        self.keys = list(self.entries)
        self.meta = json.dumps(self.entries,separators=(',',':')).encode()

    def read(self, index, offset, length):
        check(0 <= length <= 65536 and offset >= 0, 'invalid range')
        if index == -1:
            return self.meta[offset:offset+length]
        check(0 <= index < len(self.keys), 'index')
        key = self.keys[index]
        size,stamp,_ = self.entries[key]
        p = absolute(str(self.path.parent/key))
        s = plain(p)
        check((s.st_size,s.st_mtime_ns)==(size,stamp),'source changed')
        with p.open('rb') as f:
            f.seek(offset)
            return f.read(length)

    def prefix(self,index,length):
        h=hashlib.sha256()
        for off in range(0,length,65536):
            h.update(self.read(index,off,min(length-off,65536)))
        return h.hexdigest()

    def verify(self):
        check(summary(manifest(self.path))==summary(self.entries),'source changed')
        return summary(self.entries)

class Sink:
    def __init__(self, dest, name, tree):
        self.parent = absolute(dest)
        check(self.parent.is_dir(),'receiving parent missing')
        self.target = self.parent/part(name)
        check(not os.path.lexists(self.target),'destination exists')
        self.tree = tree
        self.stage = self.parent/('.uu-'+digest((name+tree).encode()))
        self.stage.mkdir(exist_ok=True)
        plain(self.stage)
        self.name = name

    def begin(self, key, size, expected):
        components = key.rstrip('/').split('/')
        check(components[0]==self.name,'wrong root')
        self.path = absolute(str(self.stage.joinpath(*(part(x) for x in components))))
        self.size,self.expected = size,expected
        if key.endswith('/'):
            self.path.mkdir(exist_ok=True)
            return [0,None]
        if self.path.exists():
            check(self.path.is_file() and self.path.stat().st_size<=size,'invalid partial')
            check(self.path.stat().st_nlink==1,'hard link')
        else:
            self.path.touch(exist_ok=False)
        return [self.path.stat().st_size,sha(self.path)]

    def write(self, offset, data):
        p=absolute(str(self.path))
        s=plain(p)
        check(s.st_nlink==1 and 0<=offset<=s.st_size and offset+len(data)<=self.size,'invalid write')
        with p.open('r+b',buffering=0) as f:
            f.seek(offset)
            if offset < s.st_size:
                check(f.read(len(data))==data,'conflicting replay')
            else:
                check(f.write(data)==len(data),'short write')
        return offset+len(data)

    def finish_file(self):
        check(self.path.stat().st_size==self.size and sha(self.path)==self.expected,'file mismatch')
        return self.expected

    def commit(self):
        root=self.stage/self.name
        check(summary(manifest(root))==self.tree,'tree mismatch')
        check(not os.path.lexists(self.target),'destination exists')
        root.rename(self.target)
        self.stage.rmdir()
        return self.tree
