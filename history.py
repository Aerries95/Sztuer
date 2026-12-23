"""Project snapshots with immutable content and a recoverable directory swap."""
import hashlib
import json
import flowboards
import mind
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from library import native_hide


class History:
    def __init__(self, lib):
        self.lib = lib
        self.root = lib.home.parent / "History"
        self.blobs = self.root / "content"
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.cache = {}
        lib.db.executescript("""
            CREATE TABLE IF NOT EXISTS revisions(
              id INTEGER PRIMARY KEY,p TEXT,kind TEXT,name TEXT,created REAL,body TEXT);
            CREATE INDEX IF NOT EXISTS project_history ON revisions(p,kind,id);
            CREATE TABLE IF NOT EXISTS appearance(p TEXT PRIMARY KEY, brightness INTEGER,
              blur INTEGER, glass INTEGER, background TEXT);
            CREATE TABLE IF NOT EXISTS swapped(p TEXT PRIMARY KEY,token TEXT);
        """)
        for journal in self.root.glob("*.swap"):
            self.recover(journal)

    def recover(self, journal):
        p, token = json.loads(journal.read_text())
        path = self.lib.home / p
        old = self.lib.home / (token + ".previous")
        new = self.lib.home / (token + ".next")
        committed = self.lib.rows("select 1 from swapped where p=? and token=?", (p,token))
        if old.exists() and not committed:
            if path.exists():
                shutil.rmtree(path)
            old.rename(path)
        if old.exists():
            shutil.rmtree(old)
        if new.exists():
            shutil.rmtree(new)
        journal.unlink()

    def blob(self, path, info):
        key = (str(path),info.st_ino,info.st_mtime_ns,info.st_ctime_ns,info.st_size)
        digest = self.cache.get(key)
        if digest and (self.blobs/digest).exists():
            return digest
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
        if not (self.blobs/digest).exists():
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as out:
                temp = Path(out.name)
            try:
                shutil.copyfile(path,temp)
                with temp.open("rb") as stream:
                    if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
                        raise ValueError("文件正在变化，请稍后重试。")
                temp.replace(self.blobs/digest)
            finally:
                temp.unlink(missing_ok=True)
        self.cache[key] = digest
        return digest

    def capture(self,p):
        lib = self.lib
        lib.project(p)
        files = []
        root = lib.home/p
        for path in root.rglob("*"):
            info = path.lstat()
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("目录包含重解析点，无法制作完整快照。")
            digest = None if path.is_dir() else self.blob(path,info)
            files.append([path.relative_to(root).as_posix(),digest,bool(info.st_file_attributes & 2),info.st_mtime_ns])
        return {**mind.snapshot(lib,p),"boards":flowboards.snapshot(lib,p),"files":lib.rows("select * from files where p=? order by rowid",(p,)),
                "shortcuts":lib.shortcuts(p),
                "nodes":lib.rows("select * from nodes where p=? order by rowid",(p,)),
                "edges":lib.rows("select * from edges where p=?",(p,)),
                "directory_binds":lib.rows("select * from directory_binds where p=?",(p,)),
                "binds":lib.rows("select n,f from binds join nodes on nodes.id=n where p=?",(p,)),
                "appearance":lib.rows("select * from appearance where p=?",(p,)), "disk":files}

    def graph(self,p):
        lib=self.lib
        return dict(**mind.snapshot(lib,p),graph=True,nodes=lib.rows("select * from nodes where p=? order by rowid",(p,)),
                    shortcuts=lib.shortcuts(p),
                    edges=lib.rows("select * from edges where p=?",(p,)),
                    binds=lib.rows("select n,f from binds join nodes on n=nodes.id where p=?",(p,)),
                    directory_binds=lib.rows("select * from directory_binds where p=?",(p,)))

    def save(self,p,kind,name,body):
        with self.lib.db:
            self.record(p,kind,name,body)

    def record(self,p,kind,name,body):
        self.lib.db.execute("insert into revisions(p,kind,name,created,body) values(?,?,?,?,?)",
                                (p,kind,name,time.time(),json.dumps(body,ensure_ascii=False)))
        if kind=="undo":
            self.lib.db.execute("delete from revisions where p=? and kind='redo'",(p,))
            self.lib.db.execute("""delete from revisions where p=? and kind='undo' and id not in
                  (select id from revisions where p=? and kind='undo' order by id desc limit 30)""",(p,p))

    def visibility(self,p,f,mode,previous=None,consume=None):
        lib=self.lib
        item=lib.file(p,f)
        path=lib.path(p,f)
        system=mode=="system"
        old=bool(path.stat().st_file_attributes & 2) if system else bool(item["soft"])
        new=not old if previous is None else previous
        changed=False
        try:
            with lib.db:
                if system:
                    native_hide(path,new)
                    changed=True
                else:
                    lib.db.execute("update files set soft=? where id=?",(new,f))
                if consume:
                    lib.db.execute("delete from revisions where id=? and p=?",(consume,p))
                else:
                    self.record(p,"undo","修改系统隐藏" if system else "修改可见性",
                                dict(visibility=mode,f=f,previous=old))
        except Exception:
            if changed:
                native_hide(path,old)
            raise
        return new

    def entries(self,p):
        return self.lib.rows("select id,name,created from revisions where p=? and kind='manual' order by id desc",(p,))

    def restore(self,p,body,consume=None):
        lib = self.lib
        if body.get("flowOnly"):
            with lib.db:
                flowboards.restore(lib,p,body)
                if consume:
                    lib.db.execute("delete from revisions where p=? and id=?",(p,consume))
            return
        if "nodes" in body:
            mind.upgrade(body,p)
        if body.get("graph"):
            with lib.db:
                flowboards.undo_conversion(lib,p,body)
                lib.db.execute("delete from nodes where p=?",(p,))
                lib.db.execute("delete from layouts where p=?",(p,))
                for table in ("nodes","edges","relations","layouts","binds","directory_binds","shortcuts"):
                    for row in body.get(table,[]):
                        if table=="shortcuts" and not lib.db.execute("select 1 from binds where n=? and f=?",(row["n"],row["anchor"])).fetchone():
                            continue
                        if "f" in row and not lib.db.execute("select 1 from files where p=? and id=?",(p,row["f"])).fetchone():
                            continue
                        cols=list(row)
                        lib.db.execute(f"insert into {table} ({','.join(cols)}) values ({','.join('?' for _ in cols)})",tuple(row.values()))
                if consume:
                    lib.db.execute("delete from revisions where p=? and id=?",(p,consume))
            return
        if "visibility" in body:
            self.visibility(p,body["f"],body["visibility"],body["previous"],consume)
            return
        token = uuid4().hex
        root = lib.home/p
        staging = lib.home/(token+".next")
        old = lib.home/(token+".previous")
        journal = self.root/(p+".swap")
        staging.mkdir()
        try:
            for name,digest,hidden,mtime in body["disk"]:
                target = staging/name
                if digest is None:
                    target.mkdir(parents=True,exist_ok=True)
                else:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(self.blobs/digest,target)
                    os.utime(target,ns=(mtime,mtime))
                if hidden:
                    native_hide(target,True)
            draft = journal.with_suffix(".tmp")
            draft.write_text(json.dumps([p,token]))
            draft.replace(journal)
            watch_handle = getattr(lib,"watch_handle",None)
            if watch_handle:
                import win32file
                win32file.FindCloseChangeNotification(watch_handle)
                lib.watch_handle = None
            lib.watch_identity = None
            lib.watch_pending = True
            root.rename(old)
            staging.rename(root)
            with lib.db:
                flowboards.restore(lib,p,body)
                for table in ("files","nodes","appearance","layouts"):
                    lib.db.execute(f"delete from {table} where p=?",(p,))
                for table in ("files","nodes","binds","directory_binds","edges","relations","layouts","appearance","shortcuts"):
                    for row in body.get(table,[]):
                        cols = list(row)
                        lib.db.execute(f"insert into {table} ({','.join(cols)}) values ({','.join('?' for _ in cols)})",tuple(row.values()))
                lib.db.execute("insert or replace into swapped values(?,?)",(p,token))
                if consume:
                    lib.db.execute("delete from revisions where p=? and id=?",(p,consume))
        finally:
            self.cache.clear()
            if journal.exists():
                self.recover(journal)
            elif staging.exists():
                shutil.rmtree(staging)

