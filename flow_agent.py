"""Shared, project-scoped drawing commands for MCP and confirmed assistant plans."""
import json
from uuid import uuid4
import flowboards as boards

TOOL={"name":"flowchart","description":"List or read editable charts, create one, or append steps to an existing chart. Use id and rev from read to append. Arrows use zero-based step index pairs. Creates drawings only.",
      "inputSchema":{"type":"object","required":["action"],"properties":{
          "action":{"enum":["list","read","create","append","arrange"]},
          "name":{"type":"string"},"id":{"type":"string"},"rev":{"type":"string"},
          "steps":{"type":"array","items":{"type":"object","properties":{
              "title":{"type":"string"},"kind":{"enum":["rectangle","diamond","ellipse"]},"node":{"type":"string"}}}},
          "links":{"type":"array","items":{"type":"array","items":{"type":"integer"}}}}}}

def validate(spec,nodes):
    steps=spec.get("steps")
    links=spec.get("links")
    if not isinstance(steps,list) or not 0<len(steps)<=100:
        raise ValueError("请提供 1 至 100 个流程步骤。")
    clean=[]
    for s in steps:
        if not isinstance(s,dict) or s.get("kind","rectangle") not in ("rectangle","diamond","ellipse"):
            raise ValueError("步骤图形无效。")
        key=s.get("node")
        if key and (not isinstance(key,str) or key not in nodes):
            raise ValueError("项目引用无效。")
        title=nodes[key]["title"] if key else s.get("title")
        if not isinstance(title,str) or not title.strip():
            raise ValueError("请填写步骤名称。")
        clean.append(dict(title=title.strip()[:100],kind=s.get("kind","rectangle"),node=key))
    if links is None:
        links=[[i,i+1] for i in range(len(clean)-1)]
    if not isinstance(links,list) or len(links)>300 or any(
        not isinstance(link,list) or len(link)!=2 or link[0]==link[1] or
        any(type(i)!=int or not 0<=i<len(clean) for i in link) for link in links):
        raise ValueError("流程箭头的步骤编号无效。")
    return dict(steps=clean,links=links,name=str(spec.get("name") or "流程草稿")[:100])

def layout(items):
    shapes=[s for s in items if s["type"] in ("rectangle","diamond","ellipse")]
    lookup={s["id"]:s for s in shapes}
    for i,s in enumerate(shapes):
        row,col=divmod(i,3)
        s.update(x=95+(2-col if row%2 else col)*300,y=140+row*190)
    for e in items:
        owner=lookup.get(e.get("containerId"))
        if owner:
            e.update(x=owner["x"]+(owner["width"]-e["width"])/2,y=owner["y"]+(owner["height"]-e["height"])/2)
        if e["type"]!="arrow":
            continue
        src=lookup.get((e.get("startBinding") or {}).get("elementId"))
        dst=lookup.get((e.get("endBinding") or {}).get("elementId"))
        if not src or not dst:
            continue
        x,y=src["x"]+src["width"]/2,src["y"]+src["height"]/2
        u,v=dst["x"]+dst["width"]/2,dst["y"]+dst["height"]/2
        if y==v and abs(u-x)<=300 and x!=u:
            d=1 if u>x else -1
            x+=d*(src["width"]/2+5)
            u-=d*(dst["width"]/2+5)
            points=[[0,0],[u-x,0]]
        elif u==x:
            d=1 if v>y else -1
            y+=d*(src["height"]/2+5)
            v-=d*(dst["height"]/2+5)
            points=[[0,0],[0,v-y]]
        else:
            d=-1 if v<=y else 1
            y+=d*(src["height"]/2+5)
            v+=d*(dst["height"]/2+5)
            bend=(min(0,v-y)-42 if d<0 else max(0,v-y)+42)
            points=[[0,0],[0,bend],[u-x,bend],[u-x,v-y]]
        e.update(x=x,y=y,points=points,width=abs(u-x),height=max(q[1] for q in points)-min(q[1] for q in points))

def generate(p,spec):
    items=[]
    shapes=[]
    for step in spec["steps"]:
        key,tid=uuid4().hex,uuid4().hex
        s=dict(id=key,type=step["kind"],width=194,height=112,strokeColor="#3747ac",roughness=1,
               backgroundColor="#e3e9ff" if step["kind"]!="diamond" else "#ffe493",
               fillStyle="solid",boundElements=[dict(id=tid,type="text")])
        if step.get("node"):
            s["customData"]=dict(project=p,task=step["node"])
        items.extend([s,dict(id=tid,type="text",containerId=key,text=step["title"],originalText=step["title"],
            width=144,height=26,fontFamily=5,fontSize=20,textAlign="center",verticalAlign="middle",autoResize=False)])
        shapes.append(s)
    for i,j in spec["links"]:
        key=uuid4().hex
        for k in (i,j):
            shapes[k]["boundElements"].append(dict(id=key,type="arrow"))
        def binding(k):
            return dict(elementId=shapes[k]["id"],gap=5,focus=0)
        items.append(dict(type="arrow",id=key,roughness=1,startArrowhead=None,endArrowhead="arrow",
                          startBinding=binding(i),endBinding=binding(j),strokeColor="#43455a"))
    layout(items)
    return items

def execute(lib,p,a,allow_nodes=True,record=True):
    lib.project(p)
    boards.init(lib)
    action=a.get("action")
    if action=="list":
        return boards.listing(lib,p)
    key=a.get("id")
    old=[]
    if action in ("append","read","arrange"):
        row=boards.find(lib,p,key)
        old=json.loads(row["elements"])
        if action=="read":
            return dict(id=key,name=row["name"],rev=row["rev"],elements=[
                {k:e[k] for k in ("id","type","x","y","text","containerId","startBinding","endBinding") if k in e} for e in old])
        if row["rev"]!=a.get("rev"):
            raise ValueError("画板已更新，请重新读取。")
    elif action!="create":
        raise ValueError("未知流程图操作。")
    if action=="arrange":
        layout(old)
    else:
        nodes={n["id"]:n for n in lib.rows("select id,title from nodes where p=?",(p,))} if allow_nodes else {}
        spec=validate(a,nodes)
        new=generate(p,spec)
        shift=max((s["y"]+s["height"] for s in old),default=0)
        for s in new:
            s["y"]+=shift
        old.extend(new)
    with lib.db:
        if record:
            lib.history.record(p,"undo","助手更新流程图",dict(flowOnly=True,boards=boards.snapshot(lib,p)))
        if action=="create":
            key=boards.insert(lib,p,spec["name"])
        rev=uuid4().hex
        lib.db.execute("update flowboards set rev=?,elements=? where p=? and id=?",(rev,boards.dump(old),p,key))
        return dict(id=key,rev=rev)
