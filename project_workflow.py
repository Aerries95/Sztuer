"""Branch delivery and node review records for Sztuer projects."""
import json
import os
import tempfile
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def branch(nodes,root):
    children=defaultdict(list)
    for n in nodes:
        children[n["parent"]].append(n["id"])
    result=set()
    pending=[root]
    while pending:
        key=pending.pop()
        if key not in result:
            result.add(key)
            pending.extend(children[key])
    return result


def linked_files(state,ids):
    files={f["id"]:f for f in state["files"] if not f["hidden"] and not f["inTrash"]}
    children=defaultdict(list)
    for f in files.values():
        children[f["parent"]].append(f["id"])
    owners=defaultdict(set)
    for b in state["binds"]:
        if b["n"] not in ids:
            continue
        pending=[b["f"]]
        while pending:
            f=files.get(pending.pop())
            if not f:
                continue
            if f["dir"]:
                pending.extend(children[f["id"]])
            else:
                owners[f["id"]].add(b["n"])
    return owners


def signature(state,n):
    ids=linked_files(state,{n})
    return {f["id"]:[f["name"],f.get("modified"),f["size"]] for f in state["files"] if f["id"] in ids}


def update_record(lib,p,a):
    n=lib.node(p,a["n"])
    kind=a["kind"]
    if kind=="review":
        column="review_files"
        value=json.dumps(signature(lib.state(p),n["id"]),ensure_ascii=False)
    elif kind=="lock":
        ids=branch(lib.history.graph(p)["nodes"],n["id"]) if a.get("branch") else {n["id"]}
        with lib.db:
            lib.db.executemany("update nodes set locked=? where p=? and id=?",
                               [(int(not n["locked"]),p,i) for i in ids])
        return
    elif kind in ("check","toggle","decision"):
        column="decisions" if kind=="decision" else "checks"
        records=json.loads(n[column])
        if kind=="toggle":
            idx=a["index"]
            if type(idx)!=int or not 0<=idx<len(records):
                raise ValueError("验收条目已变化。")
            records[idx]["done"]=not records[idx]["done"]
        else:
            text=a["text"].strip()
            if not text or len(text)>4000:
                raise ValueError("请输入 1 至 4000 字。")
            if kind=="decision":
                evidence=a.get("file")
                version=str(lib.path(p,evidence).stat().st_mtime_ns) if evidence else None
                records.append(dict(text=text,reason=a.get("reason","").strip()[:4000],file=evidence,version=version,
                                    date=datetime.now().isoformat(timespec="minutes")))
            else:
                records.append(dict(text=text,done=False))
        value=json.dumps(records,ensure_ascii=False)
    else:
        raise ValueError("未知记录类型。")
    with lib.db:
        lib.db.execute(f"update nodes set {column}=? where p=? and id=?",(value,p,n["id"]))


def deliver(lib,p,root,dest,font):
    from graph_png import render_graph
    lib.node(p,root)
    state=lib.state(p)
    ids=branch(state["nodes"],root)
    owners=linked_files(state,ids)
    state["nodes"]=[n for n in state["nodes"] if n["id"] in ids]
    state["edges"]=[e for e in state["edges"] if e["src"] in ids and e["dst"] in ids]
    titles={n["id"]:n["title"] for n in state["nodes"]}
    dest=Path(dest).absolute()
    if dest.is_relative_to(lib.home):
        raise ValueError("请选择项目资料库以外的交付位置。")
    base=lib.path(p,None)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        bundle=Path(tmp)/"branch.zip"
        manifest=[]
        with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as archive:
            for fid,nodes in owners.items():
                path=lib.path(p,fid)
                rel=path.relative_to(base).as_posix()
                archive.write(path,"文件/"+rel)
                manifest.append(dict(path=rel,nodes=[dict(id=i,title=titles[i]) for i in sorted(nodes)]))
            with render_graph(lib,p,font,state=state) as image:
                with archive.open("分支导图.png","w") as stream:
                    image.save(stream,"PNG")
            archive.writestr("交付清单.json",json.dumps(manifest,ensure_ascii=False,indent=2))
        os.replace(bundle,dest)
