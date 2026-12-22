"""Local Excalidraw documents. All calls use the project's existing library lock."""
import json
import sqlite3
from uuid import uuid4

def dump(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)

def init(lib):
    if getattr(lib,"flow_ready",False):
        return
    if not lib.rows("select 1 from sqlite_master where name='flowboards'"):
        backup=lib.home/"before-flow.sqlite"
        if not backup.exists():
            conn=sqlite3.connect(backup)
            try:
                lib.db.backup(conn)
            finally:
                conn.close()
    lib.db.executescript("""
        create table if not exists flowboards(
            id text primary key,p text references projects,name text,rev text,elements text,view text);
        create index if not exists flow_project on flowboards(p);
        create table if not exists flowassets(p text,id text,body text,primary key(p,id));
    """)
    lib.flow_ready=True

def snapshot(lib,p):
    init(lib)
    return lib.rows("select * from flowboards where p=? order by rowid",(p,))

def restore(lib,p,body):
    if "boards" not in body:
        return
    lib.db.execute("delete from flowboards where p=?",(p,))
    for row in body["boards"]:
        lib.db.execute("insert into flowboards values(?,?,?,?,?,?)",
                       (row["id"],p,row["name"],uuid4().hex,row["elements"],row["view"]))

def find(lib,p,key):
    rows=lib.rows("select * from flowboards where p=? and id=?",(p,key))
    if not rows:
        raise ValueError("画板不存在或属于其他项目。")
    return rows[0]

def listing(lib,p):
    return lib.rows("select id,name,rev from flowboards where p=? order by rowid",(p,))

def insert(lib,p,name,elements="[]",view="{}"):
    key=uuid4().hex
    lib.db.execute("insert into flowboards values(?,?,?,?,?,?)",
                   (key,p,name,uuid4().hex,elements,view))
    return key

def opened(lib,p,key):
    r=find(lib,p,key)
    r.update(elements=json.loads(r["elements"]),view=json.loads(r["view"]),boards=listing(lib,p),files={})
    for f in {e.get("fileId") for e in r["elements"] if e.get("fileId")}:
        asset=lib.rows("select body from flowassets where p=? and id=?",(p,f))
        if asset:
            r["files"][f]=json.loads(asset[0]["body"])
    return r

def command(lib,p,a):
    lib.project(p)
    init(lib)
    action=a["action"]
    key=a.get("id")
    if action=="list":
        return listing(lib,p)
    if action=="open" and key:
        return opened(lib,p,key)
    name=str(a.get("name","流程图")).strip()[:120]
    if not name:
        raise ValueError("请输入画板名称。")
    with lib.db:
        if action in ("open","new","delete","copy","rename"):
            if action in ("delete","copy","rename"):
                old=find(lib,p,key)
                if a.get("rev",old["rev"])!=old["rev"]:
                    raise ValueError("画板已变化，请重新打开。")
                if action=="delete":
                    lib.history.record(p,"undo","删除画板",dict(flowOnly=True,boards=snapshot(lib,p)))
                    lib.db.execute("delete from flowboards where p=? and id=?",(p,key))
                    key=None
                elif action=="rename":
                    lib.db.execute("update flowboards set name=? where id=?",(name,key))
                else:
                    key=insert(lib,p,old["name"]+" 副本",old["elements"],old["view"])
            if action=="new":
                key=insert(lib,p,name)
            if not key:
                boards=listing(lib,p)
                key=boards[0]["id"] if boards else insert(lib,p,"流程图 1")
            return opened(lib,p,key)
        old=find(lib,p,key)
        rev=uuid4().hex
        if action=="save":
            elements=a["elements"]
            if not isinstance(elements,list) or any(not isinstance(e,dict) or not e.get("id") for e in elements):
                raise ValueError("画板内容无效。")
            for e in elements:
                meta=e.get("customData") or {}
                if meta.get("project")!=p:
                    for field in ("task","file","dependency"):
                        meta.pop(field,None)
            for f,item in a.get("files",{}).items():
                if item.get("id")!=f or not item.get("dataURL","").startswith("data:image/"):
                    raise ValueError("图片数据无效。")
                lib.db.execute("insert or ignore into flowassets values(?,?,?)",(p,f,dump(item)))
            changed=old["rev"]!=a["rev"]
            if changed:
                key=insert(lib,p,old["name"]+" · 冲突副本")
            lib.db.execute("update flowboards set elements=?,view=?,rev=? where id=?",
                           (dump(elements),dump(a["view"]),rev,key))
            return dict(rev=rev,id=key,conflict=changed)
        if old["rev"]!=a["rev"]:
            raise ValueError("画板已更新，请重新打开。")
        if action=="view":
            lib.db.execute("update flowboards set view=? where id=?",(dump(a["view"]),key))
            return dict(id=key,rev=old["rev"])
        if action!="convert":
            raise ValueError("未知画板操作。")
        elements=json.loads(old["elements"])
        shape=next((e for e in elements if e["id"]==a["shape"]),None)
        title=a["title"].strip()[:150]
        if not title or not shape or shape["type"] not in ("rectangle","ellipse","diamond"):
            raise ValueError("请选择带有名称的图形。")
        parent=a.get("parent") or None
        anchor=lib.node(p,parent) if parent else None
        before=lib.history.graph(p)
        node=uuid4().hex
        x=anchor["x"]+280 if anchor else 0
        y=max((n["y"]+168 for n in before["nodes"] if abs(n["x"]-x)<230),default=0)
        lib.db.execute("insert into nodes(id,p,parent,title,status,x,y,note) values(?,?,?,?,?,?,?,?)",
                       (node,p,parent,title,"待开始",x,y,""))
        before["conversion"]=[key,shape["id"],node,shape.get("customData")]
        shape["customData"]=dict(project=p,task=node)
        lib.db.execute("update flowboards set elements=?,rev=? where id=?",(dump(elements),rev,key))
        lib.history.record(p,"undo","转换流程图节点",before)
        return dict(id=key,rev=rev,node=node)

def undo_conversion(lib,p,body):
    if "conversion" not in body:
        return
    key,shape,node,meta=body["conversion"]
    for row in snapshot(lib,p):
        elements=json.loads(row["elements"])
        touched=False
        for e in elements:
            if (e.get("customData") or {}).get("task")==node:
                e.pop("customData",None)
                if meta and key==row["id"] and shape==e["id"]:
                    e["customData"]=meta
                touched=True
        if touched:
            lib.db.execute("update flowboards set elements=?,rev=? where id=?",
                           (dump(elements),uuid4().hex,row["id"]))
