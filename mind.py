"""Project mind maps. Hierarchy, task edges and annotations are independent."""
import re
import sqlite3
from graphlib import TopologicalSorter, CycleError
from uuid import uuid4
from contextlib import closing

from project_workflow import branch


def upgrade(body, p):
    nodes = body["nodes"]
    index = {n["id"]: n for n in nodes}
    parents = {n["parent"] for n in nodes}
    links = {(e["src"], e["dst"]) for e in body["edges"]}
    tree, deps = TopologicalSorter(), TopologicalSorter()
    for i, n in index.items():
        parent = n["parent"]
        if n["p"] != p or (parent and parent not in index):
            raise ValueError(f"项目 {p} 中「{n['title']}」的父级无效")
        if "kind" not in n:
            n.update(kind="task", summary=int(i in parents))
            if parent and (parent, i) not in links:
                body["edges"].append(dict(p=p, src=parent, dst=i))
        if parent:
            tree.add(i, parent)
    for e in body["edges"]:
        a, b = e["src"], e["dst"]
        if e["p"] != p or any(index.get(k, {}).get("kind") != "task" for k in (a, b)):
            raise ValueError(f"项目 {p} 的依赖端点无效 {a} → {b}")
        deps.add(b, a)
    try:
        tree.prepare()
        deps.prepare()
    except CycleError as exc:
        raise ValueError("节点循环：" + " → ".join(index[k]["title"] for k in exc.args[1])) from None


def migrate(lib):
    db = lib.db
    if "kind" in {r[1] for r in db.execute("pragma table_info(nodes)")}:
        return
    if db.execute("select count(*) from projects").fetchone()[0]:
        with closing(sqlite3.connect(lib.home / ("before-mind-" + uuid4().hex + ".sqlite"))) as copy:
            db.backup(copy)
    with db:
        db.execute("begin immediate")
        for (p,) in db.execute("select id from projects"):
            body = dict(nodes=lib.rows("select * from nodes where p=?", (p,)),
                        edges=lib.rows("select * from edges where p=?", (p,)))
            upgrade(body, p)
        for col in ("kind text not null default 'task'", "summary integer default 0",
                    "manual integer default 0", "ordinal integer default 0", "reassigned integer default 0"):
            db.execute("alter table nodes add column " + col)
        db.execute("update nodes set summary=1 where id in (select parent from nodes)")
        db.execute("insert or ignore into edges select p,parent,id from nodes where parent is not null")
        db.execute("""create table relations(p text,src text references nodes on delete cascade,
            dst text references nodes on delete cascade,label text,color text,bend integer,
            primary key(p,src,dst))""")
        db.execute("create table layouts(p text primary key, direction text)")


def snapshot(lib, p):
    return dict(relations=lib.rows("select * from relations where p=?", (p,)),
                layouts=lib.rows("select * from layouts where p=?", (p,)))


def dependency(lib, p, src, dst, remove=False):
    for key in (src, dst):
        if lib.node(p, key)["kind"] != "task":
            raise ValueError("请先把两端的想法转为任务。")
    if remove:
        lib.db.execute("delete from edges where p=? and src=? and dst=?", (p, src, dst))
        return
    if lib.db.execute("""with recursive following(id) as
        (select ? union select dst from edges join following on src=id where p=?)
        select 1 from following where id=?""", (dst, p, src)).fetchone():
        raise ValueError("这条连线会形成循环依赖。")
    lib.db.execute("insert or ignore into edges values(?,?,?)", (p, src, dst))


def arrange(lib, p, full=False):
    """Balance ordered siblings in Rust. Reserve occupied bands for manual positions."""
    from graph_ops import balanced_positions
    from collections import defaultdict
    nodes = lib.rows("select * from nodes where p=? order by ordinal,rowid", (p,))
    if not nodes:
        return
    layout = lib.db.execute("select direction from layouts where p=?", (p,)).fetchone()
    direction = layout[0] if layout else "right"
    children = defaultdict(list)
    index = {n["id"]:n for n in nodes}
    for n in nodes:
        children[n["parent"]].append(n["id"])
    order = children[None].copy()
    for i in order:
        order.extend(children[i])
    if len(order)!=len(nodes):
        raise ValueError("无法整理循环分支。")
    parents = {i:index[i]["parent"] for i in order}
    coords = balanced_positions(parents, 0)
    if direction=="both":
        for root in children[None]:
            for side in (1,-1):
                group = children[root][::2] if side==1 else children[root][1::2]
                local = {k:None for k in group}
                queue = list(group)
                for k in queue:
                    queue.extend(children[k])
                    local.update((c,k) for c in children[k])
                for k,(x,y) in balanced_positions(local,280).items():
                    coords[k]=(x*side, y+coords[root][1])
    if direction=="down":
        coords={k:(y*1.32,x*.84) for k,(x,y) in coords.items()}
    fixed={i:(n["x"],n["y"]) for i,n in index.items()
           if n["locked"] or (not full and (n["manual"] or not n["parent"]))}
    occupied=defaultdict(list)
    def reserve(x,y):
        occupied[(x//230,y//195)].append((x,y))
    def overlaps(x,y):
        return any(abs(ox-x)<230 and abs(oy-y)<195
                   for a in (-1,0,1) for b in (-1,0,1)
                   for ox,oy in occupied[(x//230+a,y//195+b)])
    for x,y in fixed.values():
        reserve(x,y)
    placed=dict(fixed)
    updates=[]
    for i in order:
        if i in fixed:
            continue
        x,y=coords[i]
        parent=parents[i]
        if parent:
            x+=placed[parent][0]-coords[parent][0]
            y+=placed[parent][1]-coords[parent][1]
        x,y=round(x),round(y)
        while overlaps(x,y):
            if direction=="down":
                x+=250
            else:
                y+=210
        placed[i]=(x,y)
        reserve(x,y)
        if (x,y)!=(index[i]["x"],index[i]["y"]):
            updates.append((x,y,p,i))
    lib.db.executemany("update nodes set x=?,y=? where p=? and id=?",updates)
    if full:
        lib.db.execute("update nodes set manual=0 where p=? and locked=0",(p,))


def relation(lib,p,a):
    src,dst=a["src"],a["dst"]
    lib.node(p,src)
    lib.node(p,dst)
    if src==dst:
        raise ValueError("请选择两个不同的节点。")
    if a.get("remove"):
        lib.db.execute("delete from relations where p=? and src=? and dst=?",(p,src,dst))
        return
    color=a.get("color","#8471d6")
    label=a.get("label","").strip()
    bend=int(a.get("bend",72))
    if not re.fullmatch("#[a-fA-F0-9]{6}",color) or abs(bend)>250 or len(label)>80:
        raise ValueError("请检查关系线颜色、弧度与说明。")
    lib.db.execute("insert or replace into relations values(?,?,?,?,?,?)",(p,src,dst,label,color,bend))


def copy_branch(lib,p,key):
    body=lib.history.graph(p)
    ids=branch(body["nodes"],key)
    mapping={i:uuid4().hex for i in ids}
    for row in body["nodes"]:
        if row["id"] in mapping:
            row.update(id=mapping[row["id"]],parent=mapping.get(row["parent"],row["parent"]),
                       manual=0,locked=0,y=row["y"]+210)
            lib.db.execute(f"insert into nodes ({','.join(row)}) values ({','.join('?' for _ in row)})",tuple(row.values()))
    for table in ("relations","edges","binds","shortcuts"):
        for row in body[table]:
            fields=("src","dst") if "src" in row else ("n",)
            if all(row[k] in mapping for k in fields):
                for k in fields:
                    row[k]=mapping[row[k]]
                lib.db.execute(f"insert into {table} ({','.join(row)}) values ({','.join('?' for _ in row)})",tuple(row.values()))
    if not lib.node(p,key)["parent"]:
        bottom=max(n["y"] for n in body["nodes"])+230
        lib.db.execute("update nodes set y=? where id=?",(bottom,mapping[key]))
    arrange(lib,p,full=False)
    return mapping[key]


def command(lib,p,a):
    db=lib.db
    action=a["action"]
    if action=="layout":
        direction=a["direction"]
        if direction not in ("right","both","down"):
            raise ValueError("未知布局方向。")
        db.execute("insert or replace into layouts values(?,?)",(p,direction))
        arrange(lib,p,True)
        return
    if action=="move":
        for point in a["positions"]:
            if lib.node(p,point["id"])["locked"]:
                raise ValueError("请先解锁节点。")
            db.execute("update nodes set manual=1,x=?,y=? where p=? and id=?",
                       (round(point["x"]),round(point["y"]),p,point["id"]))
        return
    if action=="dependency":
        return dependency(lib,p,a["src"],a["dst"],a.get("remove"))
    if action=="relation":
        return relation(lib,p,a)
    if action=="add":
        title=a["title"].strip()
        if not 1<=len(title)<=150:
            raise ValueError("请输入 1 至 150 字的标题。")
        parent=a.get("parent") or None
        if parent:
            lib.node(p,parent)
        siblings=[r[0] for r in db.execute("select id from nodes where p=? and parent is ? order by ordinal,rowid",(p,parent))]
        key=uuid4().hex
        after=a.get("after")
        siblings.insert(siblings.index(after)+1 if after in siblings else len(siblings),key)
        x,y=round(a.get("x",0)),round(a.get("y",0))
        if not parent:
            while db.execute("select 1 from nodes where p=? and abs(x-?)<230 and abs(y-?)<195",(p,x,y)).fetchone():
                y+=210
        db.execute("""insert into nodes(id,p,parent,title,status,x,y,note,kind,manual)
            values(?,?,?,?,'待开始',?,?,'','idea',?)""",(key,p,parent,title,x,y,int(bool(a.get("manual")))))
        db.executemany("update nodes set ordinal=? where id=?",enumerate(siblings))
        if parent:
            arrange(lib,p)
        return key
    key=a["n"]
    n=lib.node(p,key)
    if action=="parent":
        parent=a.get("parent") or None
        if parent:
            lib.node(p,parent)
        descendants=branch(lib.rows("select id,parent from nodes where p=?",(p,)),key)
        if parent in descendants:
            raise ValueError("分支不能移动到自己或后代上。")
        if n["locked"]:
            raise ValueError("请先解锁位置。")
        db.execute("update nodes set parent=?,reassigned=1,ordinal=(select coalesce(max(ordinal),0)+1 from nodes where p=? and parent is ?) where id=?",(parent,p,parent,key))
        db.executemany("update nodes set manual=0 where id=?",[(k,) for k in descendants])
        arrange(lib,p)
    elif action=="convert":
        kind=a["kind"]
        if kind not in ("idea","task"):
            raise ValueError("未知的节点类型。")
        if kind=="idea":
            where=" where p=? and (src=? or dst=?)"
            if db.execute("select 1 from edges"+where,(p,key,key)).fetchone() and not a.get("confirm"):
                raise ValueError("请先确认解除依赖。")
            db.execute("delete from edges"+where,(p,key,key))
        db.execute("update nodes set kind=?,summary=? where id=?",(kind,int(bool(a.get("summary",False))),key))
    elif action=="copy":
        return copy_branch(lib,p,key)
    else:
        raise ValueError("未知导图操作。")
    return key
