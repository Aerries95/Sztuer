"""Project activity journal and Windows directory change notifications."""
import json
import time
from pathlib import Path

import win32event
import win32file


def event(lib,p,title,lines):
    with lib.db:
        lib.db.execute("insert into timeline(p,created,title,details) values(?,?,?,?)",
                       (p,time.time(),title,json.dumps(lines,ensure_ascii=False)))


def changes(before,after):
    lines=[]
    for table,label in (("files","文件"),("nodes","节点")):
        if table not in before or table not in after:
            continue
        old={r["id"]:r for r in before[table]}
        new={r["id"]:r for r in after[table]}
        for key in sorted(old.keys()|new.keys()):
            a,b=old.get(key),new.get(key)
            if a==b:
                continue
            row=b or a
            title=row.get("name",row.get("title",""))
            if not a or not b:
                lines.append(f"{label} · {title} · "+("新增" if b else "删除"))
            elif a.get("status")!=b.get("status"):
                lines.append(f"{title} · {a['status']} → {b['status']}")
            elif a.get("decisions")!=b.get("decisions"):
                lines.extend(f"{title} · {d['text']} · {d.get('reason','')}" for d in json.loads(b["decisions"]) if d not in json.loads(a["decisions"]))
            elif a.get("name")!=b.get("name"):
                lines.append(f"{a['name']} → {title}")
            else:
                lines.append(f"{label} · {title}")
    return lines


def watch(lib,p):
    root=lib.path(p,None)
    identity=(p,root.stat().st_ino)
    if getattr(lib,"watch_identity",None)!=identity:
        if getattr(lib,"watch_handle",None):
            win32file.FindCloseChangeNotification(lib.watch_handle)
            lib.watch_handle=None
        lib.watch_handle=win32file.FindFirstChangeNotification(str(root),True,1|2|4|8|16)
        lib.watch_identity=identity
        lib.watch_pending=True
    if win32event.WaitForSingleObject(lib.watch_handle,0)==win32event.WAIT_OBJECT_0:
        win32file.FindNextChangeNotification(lib.watch_handle)
        lib.watch_pending=True
    if not lib.watch_pending:
        return None
    scanned=lib.refresh(p)
    state=lib.state(p,scanned)
    latest={path.relative_to(root).as_posix():(str(info.st_mtime_ns),info.st_size)
            for path,info in scanned.items() if not info.st_file_attributes & 16}
    rows=lib.rows("select inventory from watch_baseline where p=?",(p,))
    if rows:
        previous=json.loads(rows[0]["inventory"])
        lines=[]
        for name in sorted(previous.keys()|latest.keys()):
            if name not in latest:lines.append("移除 · "+name)
            elif name not in previous:lines.append("新增 · "+name)
            elif tuple(previous[name])!=latest[name]:lines.append("修改 · "+name)
        if lines:
            event(lib,p,"文件系统变更",lines)
    with lib.db:
        lib.db.execute("insert or replace into watch_baseline values(?,?)",(p,json.dumps(latest,ensure_ascii=False)))
    lib.watch_pending=False
    return state
