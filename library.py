"""Managed project files, stable bindings and export manifests."""
import mind
import contextlib
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import threading
import uuid
import zipfile
from sztuer_core import file_tree
from graph_ops import with_wire_colors, project_progress


STATES = ["待开始", "进行中", "审核", "完成", "搁置"]
def uid():
    return uuid.uuid4().hex


def name_ok(value):
    value = value.strip()
    if (not value or len(value) > 150 or value.endswith((".", " "))
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in value)
            or os.path.isreserved(value)):
        raise ValueError("名称含有 Windows 不支持的字符，或长度超过 150。")
    return value


def native_hide(path, hidden):
    flags = os.stat(path).st_file_attributes
    if not ctypes.windll.kernel32.SetFileAttributesW(str(path), (flags | 2) if hidden else (flags & ~2 or 128)):
        raise ctypes.WinError()


class Scan(dict):
    """Disk inventory by path for the watcher and by stable ID for state()."""
    def __init__(self):
        super().__init__()
        self.by_id = {}


class Library:
    def __init__(self, home):
        self.home = Path(home).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.home / "atlas.sqlite", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS removed_projects(id TEXT PRIMARY KEY REFERENCES projects);
            CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,p TEXT REFERENCES projects,
                parent TEXT,name TEXT,dir INTEGER,size INTEGER,soft INTEGER DEFAULT 0,
                note TEXT DEFAULT '',trash INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS nodes(id TEXT PRIMARY KEY,p TEXT REFERENCES projects,
                parent TEXT,title TEXT,status TEXT,x REAL,y REAL,note TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS binds(n TEXT REFERENCES nodes ON DELETE CASCADE,
                f TEXT REFERENCES files ON DELETE CASCADE,PRIMARY KEY(n,f));
            CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY,p TEXT REFERENCES projects,prompt TEXT,reply TEXT,attachments TEXT);
            CREATE INDEX IF NOT EXISTS chat_project ON chat(p,id);
            CREATE TABLE IF NOT EXISTS directory_binds(p TEXT REFERENCES projects,n TEXT REFERENCES nodes ON DELETE CASCADE,
                f TEXT REFERENCES files ON DELETE CASCADE,PRIMARY KEY(n,f));
            CREATE TABLE IF NOT EXISTS edges(p TEXT REFERENCES projects,
                src TEXT REFERENCES nodes ON DELETE CASCADE,dst TEXT REFERENCES nodes ON DELETE CASCADE,
                PRIMARY KEY(src,dst));
        """)
        self.db.execute("""create table if not exists shortcuts(
            n text, f text references files on delete cascade, anchor text,
            primary key(n,f), foreign key(n,anchor) references binds(n,f) on delete cascade)""")

        if "preview_file" not in {r[1] for r in self.db.execute("pragma table_info(nodes)")}:
            self.db.execute("alter table nodes add column preview_file text")
        columns={r[1] for r in self.db.execute("pragma table_info(nodes)")}
        for name,definition in (("locked","integer default 0"),("checks","text default '[]'"),
                                ("decisions","text default '[]'"),("review_files","text")):
            if name not in columns:
                self.db.execute(f"alter table nodes add column {name} {definition}")
        if "disk_id" not in {r[1] for r in self.db.execute("pragma table_info(files)")}:
            self.db.execute("alter table files add column disk_id text")
        if "sources" not in {r[1] for r in self.db.execute("pragma table_info(chat)")}:
            self.db.execute("alter table chat add column sources text default '[]'")
        self.db.execute("create table if not exists canvas_views(p text primary key,views text)")
        self.db.executescript("""create table if not exists timeline(id integer primary key,p text,created real,title text,details text);
            create index if not exists project_events on timeline(p,id);
            create table if not exists watch_baseline(p text primary key,inventory text);""")

        try:
            mind.migrate(self)
        except Exception:
            self.db.close()
            raise

    def rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, args):
        result = self.rows(sql, args)
        if not result:
            raise ValueError("找不到该项目或条目。")
        return result[0]

    def project(self, p):
        return self.one("select * from projects where id=? and id not in (select id from removed_projects)", (p,))

    def projects(self):
        return self.rows("select id,name from projects where id not in (select id from removed_projects) order by rowid")

    def file(self, p, f):
        return self.one("select * from files where id=? and p=?", (f,p))

    def node(self, p, n):
        return self.one("select * from nodes where id=? and p=?", (n,p))

    def create(self, name):
        p = uid()
        with self.db:
            self.db.execute("insert into projects values(?,?)", (p,name_ok(name)))
            (self.home/p/"文件").mkdir(parents=True)
            (self.home/p/"回收站").mkdir()
        return p

    def path(self, p, f, allow_trash=False):
        root = self.home/p
        parts = []
        while f:
            item = self.file(p,f)
            if item["trash"]:
                if not allow_trash:
                    raise ValueError("该条目在回收站中。")
                return (root/"回收站"/f).joinpath(*reversed(parts))
            parts.append(item["name"])
            f = item["parent"]
        return (root/"文件").joinpath(*reversed(parts))

    def dest(self, p, parent, name):
        self.project(p)
        if parent and not self.file(p,parent)["dir"]:
            raise ValueError("请选择文件夹。")
        target = self.path(p,parent)/name_ok(name)
        if target.exists():
            raise ValueError("目标目录已有同名条目。")
        return target

    def insert_file(self,p,parent,path):
        f = uid()
        is_dir = path.is_dir()
        self.db.execute("insert into files(id,p,parent,name,dir,size) values(?,?,?,?,?,?)",
                        (f,p,parent,path.name,is_dir,0 if is_dir else path.stat().st_size))
        if is_dir:
            for child in path.iterdir():
                self.insert_file(p,f,child)
        return f

    def folder(self,p,parent,name):
        target = self.dest(p,parent,name)
        target.mkdir()
        try:
            with self.db:
                return self.insert_file(p,parent,target)
        except Exception:
            target.rmdir()
            raise

    def new_file(self,p,parent,name):
        path=self.dest(p,parent,name)
        path.touch(exist_ok=False)
        try:
            with self.db:
                return self.insert_file(p,parent,path)
        except Exception:
            path.unlink()
            raise

    def refresh(self,p):
        # Match paths first, then use Windows file IDs to retain links across external moves.
        rows=self.rows("select * from files where p=?",(p,))
        root=self.path(p,None)
        live = {}
        by_path = {}
        for row, entry in zip(rows, file_tree(rows), strict=True):
            if not entry[1]:
                live[row["id"]] = row
                by_path[root / entry[0]] = row["id"]
        disk=[]
        scanned=Scan()
        def scan(folder):
            for path in folder.iterdir():
                info=path.lstat()
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                directory=stat.S_ISDIR(info.st_mode)
                scanned[path]=info
                disk.append((path,directory,info.st_size,str(info.st_ino)))
                if directory:
                    scan(path)
        scan(root)
        matched={path:by_path[path] for path,d,_,_ in disk if path in by_path and bool(live[by_path[path]]["dir"])==d}
        unused=set(live)-set(matched.values())
        identities={}
        for i in unused:
            identities.setdefault((live[i]["disk_id"],bool(live[i]["dir"])),[]).append(i)
        with self.db:
            for path,d,size,ino in disk:
                i=matched.get(path)
                choices=identities.get((ino,d),[])
                if i is None and len(choices)==1 and choices[0] in unused:
                    i=choices[0]
                    unused.remove(i)
                parent=matched.get(path.parent)
                if i is None:
                    i=uid()
                    self.db.execute("insert into files(id,p,parent,name,dir,size,disk_id) values(?,?,?,?,?,?,?)",(i,p,parent,path.name,d,0 if d else size,ino))
                elif (live[i]["parent"],live[i]["name"],live[i]["size"],live[i]["disk_id"])!=(parent,path.name,0 if d else size,ino):
                    self.db.execute("update files set parent=?,name=?,size=?,disk_id=? where id=?",(parent,path.name,0 if d else size,ino,i))
                matched[path]=i
                scanned.by_id[i] = scanned[path]
            for i in unused:
                self.db.execute("update files set parent=null where parent=? and trash=1",(i,))
                self.db.execute("delete from files where id=?",(i,))
        return scanned

    def import_paths(self,p,parent,sources):
        imported = []
        for source in map(Path,sources):
            source = source.absolute()
            target = self.dest(p,parent,source.name)
            if source.is_dir() and target.is_relative_to(source):
                raise ValueError("无法把目录导入到其自身内部。")
            def reject_links(path):
                if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError("请直接选择实际文件或目录，无法导入重解析点。")
            reject_links(source)
            if source.is_dir():
                for base, dirs, files in os.walk(source):
                    for child in dirs + files:
                        reject_links(Path(base)/child)
            try:
                if source.is_dir():
                    shutil.copytree(source,target)
                else:
                    shutil.copy2(source,target)
                with self.db:
                    imported.append(self.insert_file(p,parent,target))
            except Exception:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink(missing_ok=True)
                raise
        return imported

    def relocate(self,p,f,action,parent=None,name=None):
        item = self.file(p,f)
        source = self.path(p,f,allow_trash=action=="restore")
        if action == "trash":
            target = self.home/p/"回收站"/f
            parent,name,trash = item["parent"],item["name"],1
        else:
            if action=="restore":
                if not item["trash"]:
                    raise ValueError("请选择回收站中的条目。")
                parent,name = item["parent"],item["name"]
                try:
                    self.path(p,parent)
                except ValueError:
                    parent = None
            name = name or item["name"]
            if parent == item["parent"] and name == item["name"] and action != "restore":
                return
            if action=="restore":
                original = Path(name)
                suffix = 1
                while (self.path(p,parent)/name).exists():
                    name = f"{original.stem}（恢复 {suffix}）{original.suffix}"
                    suffix += 1
            target = self.dest(p,parent,name)
            if target.is_relative_to(source):
                raise ValueError("无法将文件夹移入其子目录。")
            trash = 0
        source.rename(target)
        try:
            with self.db:
                self.db.execute("update files set parent=?,name=?,trash=? where id=?", (parent,name,trash,f))
        except Exception:
            target.rename(source)
            raise

    def state(self,p,scanned=None):
        self.project(p)
        files = self.rows("select * from files where p=? order by dir desc,name collate nocase",(p,))
        index = {i["id"]:i for i in files}
        root = self.path(p, None)
        new_ids = []
        if scanned is None:
            tree = file_tree(files, root)
        else:
            hidden = {key for key, info in scanned.by_id.items() if info.st_file_attributes & 2}
            tree = file_tree(files, system_hidden=hidden)
        for item, (relative, removed, hidden, system, size, modified) in zip(files, tree, strict=True):
            item.update(inTrash=removed, hidden=hidden, system=system)
            if removed:
                continue
            info = scanned.by_id.get(item["id"]) if scanned is not None else None
            if info is not None:
                modified, size = str(info.st_mtime_ns), info.st_size
            if modified is not None:
                item["modified"] = modified
                if not item["dir"]:
                    item["size"] = size
                if not item.get("disk_id"):
                    try:
                        info = info or (root / relative).lstat()
                    except FileNotFoundError:
                        continue
                    item["disk_id"] = str(info.st_ino)
                    new_ids.append((item["disk_id"], item["id"]))
        if new_ids:
            with self.db:
                self.db.executemany("update files set disk_id=? where id=?",new_ids)
        nodes = self.rows("select * from nodes where p=? order by rowid",(p,))
        binds = self.rows("select n,f from binds join nodes on n=nodes.id where p=?",(p,))
        pending={n["id"] for n in nodes if n["status"] in ("审核","完成") and n["review_files"] is None}
        if pending:
            import json
            from project_workflow import linked_files
            baselines={i:{} for i in pending}
            for fid,owners in linked_files(dict(files=files,binds=binds),pending).items():
                f=index[fid]
                for i in owners:
                    baselines[i][fid]=[f["name"],f.get("modified"),f["size"]]
            with self.db:
                for n in nodes:
                    if n["id"] in pending:
                        n["review_files"]=json.dumps(baselines[n["id"]],ensure_ascii=False)
                        self.db.execute("update nodes set review_files=? where id=?",(n["review_files"],n["id"]))
        return dict(**mind.snapshot(self,p),p=p,projects=self.projects(),files=files,nodes=with_wire_colors(nodes),binds=binds,progress=project_progress(nodes),
                    shortcuts=self.shortcuts(p),
                    edges=self.rows("select src,dst from edges where p=?",(p,)))

    def edit_node(self,p,a):
        self.project(p)
        n = a.get("id") or uid()
        parent = a.get("parent")
        if parent:
            ancestor = parent
            while ancestor:
                if ancestor==n:
                    raise ValueError("前置节点不能形成循环。")
                ancestor = self.node(p,ancestor)["parent"]
        title = a["title"].strip()
        if not title or a["status"] not in STATES:
            raise ValueError("请填写节点名称并选择状态。")
        with self.db:
            if a.get("id"):
                previous=self.node(p,n)
                if previous["kind"]=="idea" and previous["status"]!=a["status"]:
                    raise ValueError("请先转为任务。")
                if previous["status"]!=a["status"] and a["status"]=="完成":
                    import json
                    missing=[c["text"] for c in json.loads(previous["checks"]) if not c["done"]]
                    if missing:
                        raise ValueError("待验收："+ "、".join(missing))
                self.db.execute("update nodes set parent=?,title=?,status=?,x=?,y=?,note=? where id=?",
                    (parent,title,a["status"],a["x"],a["y"],a.get("note",""),n))
            else:
                self.db.execute("insert into nodes(id,p,parent,title,status,x,y,note) values(?,?,?,?,?,?,?,?)",
                    (n,p,parent,title,a["status"],a["x"],a["y"],a.get("note","")))
            if a["status"]=="进行中" and a.get("kind","task")=="task":
                self.db.execute("""with recursive links(src,dst) as (
                    select src,dst from edges where p=?
                ), upstream(id) as (select src from links where dst=?
                    union select src from links join upstream on dst=id)
                    update nodes set status='进行中' where p=? and status='待开始' and id in upstream""",(p,n,p))
        return n

    def shortcuts(self,p):
        return self.rows("select n,f,anchor from shortcuts join nodes on n=nodes.id where p=? order by shortcuts.rowid",(p,))

    def pin(self,p,n,f,enabled):
        self.node(p,n)
        with self.db:
            if not enabled:
                self.db.execute("delete from shortcuts where n=? and f=?",(n,f))
                return
            self.path(p,f)
            bound={r[0] for r in self.db.execute("select f from binds where n=?",(n,))}
            anchor=f
            while anchor and anchor not in bound:
                anchor=self.file(p,anchor)["parent"]
            if not anchor:
                raise ValueError("该文件已不在节点的关联目录中。")
            self.db.execute("insert or replace into shortcuts(n,f,anchor) values(?,?,?)",(n,f,anchor))

    def bind(self,p,n,f,remove=False):
        self.node(p,n)
        self.path(p,f)
        with self.db:
            self.db.execute("delete from binds where n=? and f=?" if remove else
                            "insert or ignore into binds values(?,?)",(n,f))

    def manifest(self,p,mode):
        if mode not in ("all","visible","hidden"):
            raise ValueError("请选择隐藏项范围。")
        self.project(p)
        rows = self.rows("""select id,parent,name,dir,size,soft,trash from files
                            where p=? order by dir desc,name collate nocase""", (p,))
        tree = file_tree(rows, self.path(p, None), mode)
        result = []
        for item, entry in zip(rows, tree, strict=True):
            if entry is None:
                continue
            relative, _, hidden, _, size, _ = entry
            result.append(dict(id=item["id"], path=relative, dir=item["dir"], hidden=hidden,
                               size=item["size"] if item["dir"] or size is None else size))
        return result

    def export(self,p,mode,fmt,dest,expected):
        entries = self.manifest(p,mode)
        if entries != expected:
            raise ValueError("项目内容已变化，请重新查看导出清单。")
        dest = Path(dest).absolute()
        if dest.exists() or dest.is_relative_to(self.home):
            raise ValueError("请选择资料库以外的新名称，目标必须尚不存在。")
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            stage = Path(temp)/"content"
            stage.mkdir()
            source = self.path(p, None)
            checks = []
            for e in entries:
                target = stage/e["path"]
                if e["dir"]:
                    target.mkdir(parents=True,exist_ok=True)
                else:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source / e["path"], target)
                    with target.open("rb") as stream:
                        checks.append(f"{hashlib.file_digest(stream,'md5').hexdigest()}  {e['path']}")
            manifest = stage/"MD5SUMS.txt"
            while manifest.exists():
                manifest = manifest.with_name("_"+manifest.name)
            manifest.write_text("\n".join(checks)+"\n",encoding="utf-8")
            if fmt=="folder":
                stage.rename(dest)
            else:
                archive = Path(temp)/("package."+fmt)
                if fmt=="zip":
                    with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as out:
                        for path in stage.rglob("*"):
                            out.write(path,path.relative_to(stage))
                elif fmt=="7z":
                    subprocess.run([str(Path(os.environ["SystemRoot"])/"System32/tar.exe"),"-caf",
                                    str(archive),"-C",str(stage),"."],check=True,capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    raise ValueError("未知的压缩格式。")
                archive.rename(dest)
        return str(dest)

