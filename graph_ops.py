"""Canvas commands shared by local and assistant workflows."""
import uuid
import colorsys
import hashlib
from sztuer_core import compute
import mind


def project_progress(nodes):
    tasks=[n["status"] for n in nodes if n.get("kind","task")=="task" and not n.get("summary")]
    remaining=set(tasks)-{"完成"}
    if not tasks or set(tasks)=={"待开始"}:
        status="待开始"
    elif not remaining:
        status="完成"
    elif remaining=={"搁置"}:
        status="搁置"
    elif remaining=={"审核"}:
        status="审核"
    else:
        status="进行中"
    return dict(status=status,total=len(tasks),done=tasks.count("完成"))


def with_wire_colors(nodes):
    for node in nodes:
        seed=hashlib.blake2s(node["id"].encode(),digest_size=4).digest()
        hue=int.from_bytes(seed,"big")/2**32
        rgb=colorsys.hls_to_rgb(hue,.48,.47)
        node["wire_color"]="#"+"".join(f"{round(channel*255):02x}" for channel in rgb)
    return nodes


def make_node(lib,p,title,x,y,parent=None,f=None,kind="task"):
    n = lib.edit_node(p,dict(title=title,status="待开始",x=x,y=y,parent=parent))
    with lib.db:
        lib.db.execute("update nodes set kind=? where id=?",(kind,n))
    if f:
        lib.bind(p,n,f)
    return n


def file_point(lib,p,f,x,y):
    item=lib.file(p,f)
    lib.path(p,f)
    n=make_node(lib,p,item["name"],x,y,f=f,kind="idea")
    if not item["dir"]:
        with lib.db:
            lib.db.execute("update nodes set preview_file=? where id=?",(f,n))
    return n


def connect(lib,p,src,dst,remove=False,flow=False):
    from mind import dependency
    with lib.db:
        dependency(lib,p,src,dst,remove)


def balanced_positions(parents,origin):
    indexes = {key: i for i, key in enumerate(parents)}
    tree = [indexes[p] if p is not None else None for p in parents.values()]
    coords = compute("balance", origin, tree)
    return {key: tuple(point) for key, point in zip(parents, coords, strict=True)}


def directory_node_id(p,f):
    return "dir-"+uuid.uuid5(uuid.NAMESPACE_URL,p+"/"+f).hex


def arrange_canvas(lib,p,aspect=1.7):
    with lib.db:
        mind.arrange(lib,p,True)


def directory_map(lib,p,include_hidden=False):
    state=lib.state(p)
    files=[f for f in state["files"] if not f["inTrash"] and (include_hidden or not f["hidden"])]
    def key(f):
        return directory_node_id(p,f)
    folders=[f for f in files if f["dir"]]
    parents={key("root"):None}
    titles={key("root"):lib.project(p)["name"]}
    for f in folders:
        parents[key(f["id"])]=key(f["parent"] or "root")
        titles[key(f["id"])]=f["name"]
    wanted=set(parents)
    other=[n for n in state["nodes"] if not n["id"].startswith("dir-")]
    origin=max((n["x"]+300 for n in other),default=0)
    positions=balanced_positions(parents,origin)
    entries=[(n,p,parent,titles[n],"待开始",*positions[n],"") for n,parent in parents.items()]
    with lib.db:
        for old in state["nodes"]:
            if old["id"].startswith("dir-") and old["id"] not in wanted:
                lib.db.execute("update nodes set parent=null where parent=?",(old["id"],))
                lib.db.execute("delete from nodes where id=?",(old["id"],))
        lib.db.executemany("""insert into nodes(id,p,parent,title,status,x,y,note,kind) values(?,?,?,?,?,?,?,?,'idea') on conflict(id) do update set
            parent=excluded.parent,title=excluded.title,reassigned=0,manual=0,x=case when locked then x else excluded.x end,y=case when locked then y else excluded.y end""",entries)
        lib.db.execute("delete from binds where (n,f) in (select n,f from directory_binds where p=?)",(p,))
        lib.db.execute("delete from directory_binds where p=?",(p,))
        for f in files:
            n=key(f["id"] if f["dir"] else (f["parent"] or "root"))
            if lib.db.execute("insert or ignore into binds values(?,?)",(n,f["id"])).rowcount:
                lib.db.execute("insert into directory_binds values(?,?,?)",(p,n,f["id"]))

