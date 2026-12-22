"""Canvas commands shared by local and assistant workflows."""
import uuid
import math
import colorsys
import hashlib
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter


def project_progress(nodes):
    parents={n["parent"] for n in nodes if n["parent"]}
    tasks=[n["status"] for n in nodes if n["id"] not in parents]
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


def make_node(lib,p,title,x,y,parent=None,f=None):
    n = lib.edit_node(p,dict(title=title,status="待开始",x=x,y=y,parent=parent))
    if f:
        lib.bind(p,n,f)
    return n


def file_point(lib,p,f,x,y):
    item=lib.file(p,f)
    lib.path(p,f)
    n=make_node(lib,p,item["name"],x,y,f=f)
    if not item["dir"]:
        with lib.db:
            lib.db.execute("update nodes set preview_file=? where id=?",(f,n))
    return n


def connect(lib,p,src,dst,remove=False,flow=False):
    lib.node(p,src)
    target=lib.node(p,dst)
    if src==dst:
        raise ValueError("请选择两个不同的节点。")
    with lib.db:
        if remove:
            lib.db.execute("delete from edges where p=? and src=? and dst=?",(p,src,dst))
            if target["parent"]==src:
                lib.db.execute("update nodes set parent=null where id=?",(dst,))
        elif target["parent"]!=src:
            cycle=lib.db.execute("""with recursive links(a,b) as (
                select parent,id from nodes where p=? and parent is not null
                union select src,dst from edges where p=?
            ), reachable(id) as (select ? union select b from links join reachable on a=id)
            select 1 from reachable where id=?""",(p,p,dst,src)).fetchone()
            if cycle:
                raise ValueError("这条连线会形成循环依赖。")
            if not target["parent"] and not flow:
                lib.db.execute("update nodes set parent=? where id=?",(src,dst))
                lib.db.execute("delete from edges where p=? and src=? and dst=?",(p,src,dst))
            else:
                lib.db.execute("insert or ignore into edges values(?,?,?)",(p,src,dst))


def balanced_positions(parents,origin):
    """Center sibling roots in equal pairs, allowing room for the larger subtree."""
    children=defaultdict(list)
    for key,parent in parents.items():
        children[parent].append(key)
    offsets={}
    def measure(key):
        group=children[key]
        radii=[measure(k) for k in group]
        middle=len(group)//2
        reach=radii[middle] if len(group)%2 else 0
        if len(group)%2:
            offsets[group[middle]]=0
        for i in reversed(range(middle)):
            j=len(group)-1-i
            radius=max(radii[i],radii[j])
            distance=reach+radius
            offsets[group[i]],offsets[group[j]]=-distance,distance
            reach=distance+radius
        return max(105,reach)
    measure(None)
    positions={}
    def place(key,x,y):
        for child in children[key]:
            cy=y+offsets[child]
            positions[child]=(x,cy)
            place(child,x+280,cy)
    place(None,origin,0)
    return positions


def directory_node_id(p,f):
    return "dir-"+uuid.uuid5(uuid.NAMESPACE_URL,p+"/"+f).hex


def arrange_canvas(lib,p,aspect=1.7):
    nodes=lib.rows("select id,parent,x,y,locked from nodes where p=? order by rowid",(p,))
    if not nodes:
        return
    parents={n["id"]:n["parent"] for n in nodes}
    incoming={i:[] for i in parents}
    for i,parent in parents.items():
        if parent in parents:
            incoming[i].append(parent)
    for src,dst in lib.db.execute("select src,dst from edges where p=? order by rowid",(p,)):
        if src in parents and dst in parents and src not in incoming[dst]:
            incoming[dst].append(src)
    # Legacy graphs may have dependency cycles. Ignore only a cycle edge for positioning.
    while True:
        try:
            order=list(TopologicalSorter(incoming).static_order())
            break
        except CycleError as error:
            cycle=error.args[1]
            src,dst=next(((a,b) for a,b in zip(cycle,cycle[1:]) if parents[b]!=a),(cycle[0],cycle[1]))
            incoming[dst].remove(src)
    depth={}
    children=defaultdict(list)
    for i in order:
        sources=incoming[i]
        depth[i]=max((depth[s]+1 for s in sources),default=0)
        # Use one structural parent for vertical grouping; all dependencies determine the column.
        parent=parents[i] if parents[i] in sources else max(sources,key=depth.get,default=None)
        children[parent].append(i)
    # Measure each family separately. Only terminal siblings share a grid;
    # a sibling with descendants gets an uninterrupted band for its whole subtree.
    aspect=max(.45,min(4,float(aspect)))
    heights={}
    offsets={}
    for i in [*reversed(order),None]:
        group=children[i]
        if not group:
            heights[i]=180
            continue
        if len(group)>=5 and all(not children[c] and len(incoming[c])<=1 for c in group):
            columns=min(4,max(1,round(math.sqrt(len(group)*aspect*196/290)/1.25)))
            rows=math.ceil(len(group)/columns)
            heights[i]=180+(rows-1)*196
            for col in range(columns):
                part=group[col*len(group)//columns:(col+1)*len(group)//columns]
                for row,c in enumerate(part):
                    offsets[c]=(col,(row-(rows-1)/2)*196)
        else:
            gap=32
            heights[i]=sum(heights[c] for c in group)+gap*(len(group)-1)
            cursor=-heights[i]/2
            for c in group:
                offsets[c]=(0,cursor+heights[c]/2)
                cursor+=heights[c]+gap
    positions={}
    owners={child:parent for parent,group in children.items() for child in group}
    fixed={n["id"]:(n["x"],n["y"]) for n in nodes if n["locked"]}
    occupied=list(fixed.values())
    for i in order:
        if i in fixed:
            positions[i]=fixed[i]
            continue
        col,dy=offsets[i]
        parent=owners[i]
        px,py=positions[parent] if parent is not None else (-290,0)
        x=max([px+(col+1)*290]+[positions[s][0]+290 for s in incoming[i]])
        y=py+dy
        if fixed:
            for ox,oy in sorted((v for v in occupied if abs(v[0]-x)<227),key=lambda v:v[1]):
                if abs(oy-y)<196:
                    y=oy+196
            occupied.append((x,y))
        positions[i]=(x,y)
    with lib.db:
        lib.db.executemany("update nodes set x=?,y=? where p=? and id=?",
            [(*positions[n["id"]],p,n["id"]) for n in nodes if positions[n["id"]]!=(n["x"],n["y"])])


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
        lib.db.executemany("""insert into nodes(id,p,parent,title,status,x,y,note) values(?,?,?,?,?,?,?,?) on conflict(id) do update set
            parent=excluded.parent,title=excluded.title,x=excluded.x,y=excluded.y""",entries)
        lib.db.execute("delete from binds where (n,f) in (select n,f from directory_binds where p=?)",(p,))
        lib.db.execute("delete from directory_binds where p=?",(p,))
        for f in files:
            n=key(f["id"] if f["dir"] else (f["parent"] or "root"))
            if lib.db.execute("insert or ignore into binds values(?,?)",(n,f["id"])).rowcount:
                lib.db.execute("insert into directory_binds values(?,?,?)",(p,n,f["id"]))

