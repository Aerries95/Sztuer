import ctypes
import errno
import hashlib
import json
import mimetypes
import msvcrt
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote

from library import Library
from history import History
import mind
import assistant_ops
import graph_ops
import flowboards
import project_workflow as workflow
import project_activity as activity
from chatgpt_bridge import Bridge
import win32gui
import win32process

ASSETS = Path(__file__).parent/"ui"
HOME = Path(os.getenv("ATLAS_HOME") or Path(os.environ["LOCALAPPDATA"])/"IsleAtlas")
TOKEN = secrets.token_urlsafe(32)
requests = queue.Queue()


def seed(lib):
    p = lib.create("海岸视觉档案")
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        folders = ["项目简报","视觉素材","设计输出"]
        for name in folders:
            (base/name).mkdir()
        (base/folders[0]/"创作简报.md").write_text("# 海岸视觉档案\n\n主题：记录海岸的地形、潮汐与光。\n\n交付内容\n· 海岸系列视觉海报\n· 主色与辅助色规范\n· 印刷交付清单",encoding="utf8")
        (base/folders[0]/"调研笔记.txt").write_text("潮线在清晨呈现出层叠的蓝绿色。\n主视觉采用低视角的海岸剪影与暖色日轮。",encoding="utf8")
        for filename in ["潮汐色谱.png","海岸主视觉.png","海岸构成.png"]:
            shutil.copyfile(ASSETS/filename,base/folders[1]/filename)
        (base/folders[2]/"交付清单.md").write_text("# 交付清单\n\n□ 主视觉终稿\n□ 配色规范\n□ 文件校验清单",encoding="utf8")
        lib.import_paths(p,None,[base/name for name in folders])
    files = {r["name"]:r["id"] for r in lib.state(p)["files"]}
    nodes = []
    for title,status,parent,x,y,items,note in [
        ("创作简报","完成",None,0,124,["创作简报.md","调研笔记.txt"],"明确主题、受众与交付范围。"),
        ("海岸主视觉","进行中",0,284,0,["海岸主视觉.png","海岸构成.png"],"围绕日轮、海面与地形形成主视觉。"),
        ("色彩研究","完成",0,284,248,["潮汐色谱.png"],"提取潮汐、海雾与沙岸的颜色。"),
        ("设计评审","审核",1,568,0,["调研笔记.txt"],"核对画面与创作简报。"),
        ("归档交付","待开始",2,568,248,["交付清单.md"],"确认目录结构并导出最终文件。")]:
        n = lib.edit_node(p,dict(title=title,status=status,parent=None if parent is None else nodes[parent],x=x,y=y,note=note))
        if parent is not None:
            graph_ops.connect(lib,p,nodes[parent],n)
        nodes.append(n)
        for file in items:
            lib.bind(p,n,files[file])
    return p


def dialog(kind,**kw):
    event = threading.Event()
    result = {}
    requests.put((kind,kw,event,result))
    event.wait()
    if "error" in result:
        raise ValueError(result["error"])
    return result.get("value")


def dispatch(lib,op,a):
    if not hasattr(lib,"history"):
        lib.history = History(lib)
    history = lib.history
    labels = {"folder":"新建文件夹","import":"导入文件","importFolder":"导入目录","move":"移动或改名",
              "trash":"移入回收站","restore":"恢复文件",
              "note":"编辑备注","node":"编辑节点","deleteNode":"删除节点","bind":"绑定文件",
              "unbind":"解除绑定","appearance":"修改外观","rollback":"恢复项目版本"}
    p = a.get("p")
    labels.update(directoryMap="生成目录导图", dropNode="从目录创建节点", connect="连接节点", disconnect="移除连线", applyPlan="应用助手方案")
    labels.update(moveNodes="移动节点", deleteNodes="删除所选节点", importDrop="拖入项目文件", nodeFolders="按导图补建目录")
    labels.update(newFile="新建文件",nodeText="修改节点文字")
    labels["pin"]="修改节点快捷按钮"
    labels["arrangeCanvas"]="自动整理导图"
    labels["nodeRecord"]="更新节点记录"
    labels["mind"]={"move":"移动节点","add":"新建想法","copy":"复制分支","convert":"转换节点","layout":"切换布局","relation":"编辑关系线","parent":"移动分支"}.get(a.get("action"),"编辑导图")
    graph_op=op in {"mind","pin","node","nodeText","moveNodes","dropNode","deleteNode","deleteNodes","connect","disconnect","bind","unbind","directoryMap"}
    capture=history.graph if graph_op or op in ("arrangeCanvas","nodeRecord") else history.capture
    before = capture(p) if op in labels else None
    try:
        result = execute(lib,op,a)
    except Exception:
        if before is not None and capture(p)!=before:
            history.restore(p,before)
        raise
    if before is not None:
        after=capture(p)
        if op=="rollback" or after!=before:
            history.save(p,"undo",labels[op],before)
            activity.event(lib,p,labels[op],activity.changes(before,after))
    if isinstance(result,dict) and "projects" in result:
        p = result["p"]
        result["appearance"] = appearance(lib,p)
        if hasattr(lib,"bridge"):
            result["chatgptEnabled"]=bool(lib.bridge.info(p)["endpoint"])
            result["chatgptRevision"]=lib.bridge.versions.get(p,0)
        result["redo"] = lib.rows("select name from revisions where p=? and kind='redo' order by id desc limit 1",(p,))
        result["undo"] = lib.rows("select name from revisions where p=? and kind='undo' order by id desc limit 1",(p,))
    return result


def appearance(lib,p):
    rows = lib.rows("select brightness,blur,glass,background from appearance where p=?",(p,))
    return rows[0] if rows else dict(brightness=100,blur=15,glass=68,background="")


def execute(lib,op,a):
    p = a.get("p")
    def graph_result():
        if not a.get("graphOnly"):
            return lib.state(p)
        graph=lib.history.graph(p)
        return dict(graphOnly=True,p=p,nodes=graph_ops.with_wire_colors(graph["nodes"]),binds=graph["binds"],shortcuts=graph["shortcuts"],
                    relations=graph["relations"],layouts=graph["layouts"],edges=graph["edges"],projects=lib.projects(),progress=graph_ops.project_progress(graph["nodes"]))
    if op=="flow":
        return flowboards.command(lib,p,a)
    if op=="flowPNG":
        import base64,io
        from PIL import Image
        from graph_png import clipboard_formats
        raw=base64.b64decode(a["image"],validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!="PNG":
                raise ValueError("图片格式无效。")
            if a.get("copy"):
                png,dib=clipboard_formats(im.convert("RGB"))
                return dialog("clipboardImage",png=png,dib=dib)
        dest=dialog("save",title="导出流程图",initialfile="流程图.png",defaultextension=".png",filetypes=[("PNG","*.png")])
        if dest:
            Path(dest).write_bytes(raw)
        return bool(dest)
    if op=="watchFiles":
        lib.project(p)
        return activity.watch(lib,p)
    if op=="timeline":
        lib.project(p)
        return lib.rows("select id,created,title,details from timeline where p=? and id<? order by id desc limit 100",
                        (p,int(a.get("before",2**63-1))))
    if op=="nodeRecord":
        workflow.update_record(lib,p,a)
        return graph_result()
    if op=="canvasViews":
        lib.project(p)
        if "views" in a:
            with lib.db:
                lib.db.execute("insert or replace into canvas_views values(?,?)",(p,json.dumps(a["views"])))
        rows=lib.rows("select views from canvas_views where p=?",(p,))
        return json.loads(rows[0]["views"]) if rows else []
    if op=="branchDelivery":
        lib.node(p,a["n"])
        dest=dialog("save",title="按分支交付",initialfile="分支交付.zip",defaultextension=".zip",filetypes=[("ZIP","*.zip")])
        if dest:
            workflow.deliver(lib,p,a["n"],dest,ASSETS/"Xiaolai.ttf")
            activity.event(lib,p,"分支交付",[lib.node(p,a["n"])["title"],Path(dest).name])
        return bool(dest)
    if op=="init":
        projects = lib.projects()
        lib.db.execute("create table if not exists prefs(key text primary key,value text)")
        pref = dict(lib.db.execute("select key,value from prefs"))
        p = pref.get("project")
        result = lib.state(p if p and any(r["id"]==p for r in projects) else projects[0]["id"] if projects else seed(lib))
        result["dark"] = pref.get("dark")=="1"
        return result
    if op=="create":
        p = lib.create(a["name"])
        op = "state"
    if op=="restoreProject":
        with lib.db:
            if not lib.db.execute("delete from removed_projects where id=?",(a["id"],)).rowcount:
                raise ValueError("该项目已恢复或不存在。")
        return execute(lib,"state",dict(p=a["id"]))
    lib.project(p)
    if op in ("chatgptFlow","chatgptInfo","chatgptLink","chatgptGraph","chatgptOutline"):
        if not hasattr(lib,"bridge"):
            lib.bridge=Bridge(lib)
        if op=="chatgptFlow":
            return lib.bridge.allow_flow(p,a["enabled"] is True)
        if op=="chatgptLink":
            return lib.bridge.configure(p,a["enabled"] is True)
        if op=="chatgptOutline":
            return lib.bridge.allow_outline(p,a["enabled"] is True)
        if op=="chatgptGraph":
            return dict(graph_result(),revision=lib.bridge.versions.get(p,0),
                        undo=lib.rows("select name from revisions where p=? and kind='undo' order by id desc limit 1",(p,)))
        info=lib.bridge.info(p)
        if info["endpoint"]:
            lib.bridge.listen()
        return info
    if op=="removedProjects":
        return lib.rows("select id,name from projects join removed_projects using(id) order by removed_projects.rowid desc")
    if op=="deleteProject":
        target=a["id"]
        lib.project(target)
        with lib.db:
            lib.db.execute("insert into removed_projects values(?)",(target,))
            active=lib.projects()
            if target==p:
                p=active[0]["id"] if active else lib.create("未命名项目")
        return execute(lib,"state",dict(p=p))
    if op=="dragPath" or op=="openFile":
        path=lib.path(p,lib.file(p,a["f"])["id"])
        if not path.exists():
            raise ValueError("文件已不存在。")
        if op=="openFile":
            os.startfile(path)
            return True
        return str(path)
    if op=="importDrop":
        if a.get("n"):
            n=lib.node(p,a["n"])
            dest=a.get("parent")
            allowed={b["f"] for b in lib.state(p)["binds"] if b["n"]==n["id"] and lib.file(p,b["f"])["dir"]}
            if dest and dest not in allowed:
                raise ValueError("该节点与目标目录的关联已改变。")
            if not dest:
                dest=assistant_ops.ensure_node_folders(lib,p,[n["id"]])[n["id"]]
            a["parent"]=dest
        imported=lib.import_paths(p,a.get("parent"),a["paths"])
        if "x" in a and "y" in a:
            for offset,f in enumerate(imported):
                graph_ops.file_point(lib,p,f,int(a["x"])+offset*236,int(a["y"]))
        return lib.state(p)
    if op=="refresh":
        scanned=lib.refresh(p)
        return lib.state(p,scanned)
    if op=="newFile":
        created=lib.new_file(p,a.get("parent"),a["name"])
        return dict(lib.state(p),created=created)
    if op=="mind":
        with lib.db:
            key=mind.command(lib,p,a)
        return dict(graph_result(),selected=key)
    if op=="nodeText":
        n=lib.node(p,a["n"])
        key=a["field"]
        value=a["value"]
        if key not in ("title","note") or key=="title" and not value.strip():
            raise ValueError("请输入节点名称。")
        with lib.db:
            lib.db.execute("update nodes set "+key+"=? where id=?",(value.strip() if key=="title" else value,n["id"]))
        return graph_result()
    if op=="nodeFolders":
        assistant_ops.ensure_node_folders(lib,p,a["nodes"])
        return lib.state(p)
    if op=="config":
        return assistant_ops.preferences(lib)
    if op=="configure":
        return assistant_ops.configure(lib,a)
    if op=="plan":
        return assistant_ops.plan(lib,p,a.get("prompt"),a.get("attachments",[]),a.get("scope"),a.get("board"))
    if op=="chatHistory":
        return lib.rows("select id,prompt,reply,attachments,sources from chat where p=? order by id",(p,))
    if op=="pickDocs":
        paths=dialog("files",title="选择要发送给助手的文档",filetypes=[("Word 和 PDF","*.docx *.doc *.pdf")])
        if len(paths)>4:
            raise ValueError("每次最多选择四份文档。")
        if not hasattr(lib,"picked_docs"):
            lib.picked_docs={}
        selected=[]
        for path in map(Path,paths):
            token=secrets.token_hex(16)
            lib.picked_docs[p,token]=path
            selected.append({"id":token,"name":path.name})
        return selected
    if op=="applyPlan":
        board=assistant_ops.apply(lib,p,a["proposal"])
        return dict(lib.state(p),flowResult=board)
    if op=="directoryMap":
        graph_ops.directory_map(lib,p,assistant_ops.preferences(lib)["mapHidden"])
        return graph_result()
    if op=="arrangeCanvas":
        graph_ops.arrange_canvas(lib,p,a.get("aspect",1.7))
        return graph_result()
    if op=="dropNode":
        graph_ops.file_point(lib,p,a["f"],int(a["x"]),int(a["y"]))
        return graph_result()
    if op in ("connect","disconnect"):
        graph_ops.connect(lib,p,a["src"],a["dst"],op=="disconnect",a.get("flow",False))
        return graph_result()
    if op=="versions":
        return lib.history.entries(p)
    if op=="backup":
        name = str(a.get("name","")).strip()[:100]
        if not name:
            raise ValueError("请输入版本名称。")
        lib.history.save(p,"manual",name,lib.history.capture(p))
        return lib.history.entries(p)
    if op in ("undo","redo","rollback"):
        if op=="rollback":
            record=lib.one("select body from revisions where p=? and kind='manual' and id=?",(p,a["id"]))
            lib.history.restore(p,json.loads(record["body"]))
        else:
            record=lib.one("select id,body,name from revisions where p=? and kind=? order by id desc limit 1",(p,op))
            body=json.loads(record["body"])
            graph=body.get("graph") and "conversion" not in body
            reverse=lib.history.graph(p) if graph else None
            lib.history.restore(p,body,record["id"])
            if graph:
                with lib.db:
                    lib.db.execute("insert into revisions(p,kind,name,created,body) values(?,?,?,strftime('%s','now'),?)",
                        (p,"redo" if op=="undo" else "undo",record["name"],json.dumps(reverse,ensure_ascii=False)))
            else:
                with lib.db:
                    lib.db.execute("delete from revisions where p=? and kind='redo'",(p,))
            activity.event(lib,p,"撤销" if op=="undo" else "重做",[record["name"]])
        return lib.state(p)
    if op=="appearance":
        settings = appearance(lib,p)
        if a.get("pick"):
            selected = dialog("image",title="选择背景图片",filetypes=[("图片","*.png *.jpg *.jpeg *.webp *.bmp")])
            if not selected:
                return lib.state(p)
            path = Path(selected)
            from PIL import Image
            with Image.open(path) as im:
                if im.format not in ("JPEG","PNG","WEBP","BMP"):
                    raise ValueError("请选择支持的图片格式。")
                im.verify()
            settings["background"] = lib.history.blob(path,path.stat())
        if a.get("clear"):
            settings["background"] = ""
        for key,low,high in (("brightness",30,160),("blur",0,40),("glass",20,100)):
            if key in a:
                settings[key] = max(low,min(high,int(a[key])))
        with lib.db:
            lib.db.execute("insert or replace into appearance values(?,?,?,?,?)",(p,settings["brightness"],settings["blur"],settings["glass"],settings["background"]))
        return lib.state(p)
    if op in ("state","prefs"):
        with lib.db:
            lib.db.execute("insert or replace into prefs values('project',?)",(p,))
            if op=="prefs":
                lib.db.execute("insert or replace into prefs values('dark',?)",("1" if a["dark"] else "0",))
        if op=="prefs":
            return True
    f,n = a.get("f"),a.get("n")
    if op=="state":
        return lib.state(p)
    if op=="projects":
        cards = []
        for project in lib.projects():
            state=lib.state(project["id"])
            files = [f for f in state["files"]
                     if not f["hidden"] and not f["inTrash"] and not f["dir"]]
            files.sort(key=lambda f: Path(f["name"]).suffix.lower() not in (".png",".jpg",".jpeg",".webp"))
            cards.append(dict(**project,count=len(files),preview=files[:3],progress=state["progress"]))
        return cards
    if op=="folder":
        lib.folder(p,a.get("parent"),a["name"])
    elif op in ("import","importFolder"):
        sources = dialog("files" if op=="import" else "directory",title="选择要复制到项目的文件或目录")
        if sources:
            lib.import_paths(p,a.get("parent"),sources if op=="import" else [sources])
    elif op in ("move","trash","restore"):
        lib.relocate(p,f,op,a.get("parent"),a.get("name"))
    elif op in ("soft","system"):
        value=lib.history.visibility(p,f,op)
        if a.get("delta"):
            return dict(f=f,value=value,undo=[dict(name="修改可见性" if op=="soft" else "修改系统隐藏")])
    elif op=="note":
        lib.path(p,f)
        with lib.db:
            lib.db.execute("update files set note=? where id=?", (a["note"],f))
    elif op=="node":
        previous=lib.node(p,a["id"])["status"] if a.get("id") else None
        edited=lib.edit_node(p,a)
        if a["status"] in ("审核","完成") and previous!=a["status"]:
            workflow.update_record(lib,p,dict(n=edited,kind="review"))
    elif op=="moveNodes":
        updates = []
        for item in a["positions"]:
            lib.node(p,item["id"])
            updates.append((int(item["x"]),int(item["y"]),p,item["id"]))
        with lib.db:
            lib.db.executemany("update nodes set x=?,y=? where p=? and id=?",updates)
    elif op in ("deleteNode","deleteNodes"):
        selected = {n} if op=="deleteNode" else set(a["ids"])
        parents = dict(lib.db.execute("select id,parent from nodes where p=?",(p,)))
        if not selected.issubset(parents):
            raise ValueError("选区中有节点已不存在。")
        reparent = []
        for child,parent_id in parents.items():
            if child in selected or parent_id not in selected:
                continue
            while parent_id in selected:
                parent_id = parents[parent_id]
            reparent.append((parent_id,child))
        with lib.db:
            lib.db.executemany("update nodes set parent=? where id=?",reparent)
            lib.db.executemany("delete from nodes where id=?",((i,) for i in selected))
            mind.arrange(lib,p)
    elif op=="pin":
        lib.pin(p,n,f,a["enabled"] is True)
        return graph_result()
    elif op in ("bind","unbind"):
        lib.bind(p,n,f,op=="unbind")
    elif op in ("graphPng","copyGraphPng"):
        from graph_png import clipboard_formats,render_graph,save_graph
        if not lib.rows("select 1 from nodes where p=? limit 1",(p,)):
            raise ValueError("画布还没有节点。")
        if op=="copyGraphPng":
            with render_graph(lib,p,ASSETS/"Xiaolai.ttf",bool(a.get("hidden"))) as canvas:
                png,dib=clipboard_formats(canvas)
            return dialog("clipboardImage",png=png,dib=dib)
        dest=dialog("save",title="导出完整导图",initialfile=lib.project(p)["name"]+".png",
                    defaultextension=".png",filetypes=[("PNG 图片","*.png")])
        if dest:
            save_graph(lib,p,Path(dest),ASSETS/"Xiaolai.ttf",bool(a.get("hidden")))
        return bool(dest)
    elif op=="manifest":
        return lib.manifest(p,a["mode"])
    elif op=="export":
        name = lib.project(p)["name"]
        fmt = a["format"]
        if fmt=="folder":
            dest = dialog("directory",title="选择导出的父目录")
            dest = Path(dest)/name if dest else None
        elif fmt in ("zip","7z"):
            dest = dialog("save",title="导出项目包",initialfile=name+"."+fmt,defaultextension="."+fmt,
                          filetypes=[(fmt.upper(),"*."+fmt)])
        else:
            raise ValueError("请选择导出格式。")
        if dest:
            result=lib.export(p,a["mode"],fmt,dest,a["entries"])
            activity.event(lib,p,"项目交付",[Path(dest).name]+[entry["path"] for entry in a["entries"]])
            return result
        return None
    elif op=="text":
        path = lib.path(p,f)
        with path.open("rb") as stream:
            data = stream.read(256*1024)
        for encoding in ("utf-8-sig","gb18030"):
            try:
                return data.decode(encoding)
            except UnicodeError:
                pass
        return data.decode("utf8","replace")
    else:
        raise ValueError("未知操作。")
    return graph_result() if op in ("node","moveNodes","deleteNode","deleteNodes","bind","unbind") else lib.state(p)


def make_server(lib):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def send(self,data,kind,status=200):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; worker-src 'self' blob:; object-src 'none'; frame-src 'self'; base-uri 'none'; frame-ancestors 'self'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parts = unquote(urlsplit(self.path).path).strip("/").split("/")
            if parts[0]!=TOKEN:
                return self.send(b"","text/plain",404)
            try:
                if len(parts)==4 and parts[1]=="background":
                    with lib.lock:
                        current = appearance(lib,parts[2])["background"]
                        if not current or current!=parts[3]:
                            raise ValueError()
                        path = lib.history.blobs/current
                        from PIL import Image
                        with Image.open(path) as im:
                            kind=Image.MIME[im.format]
                        data=path.read_bytes()
                elif len(parts)==4 and parts[1]=="media":
                    with lib.lock:
                        lib.project(parts[2])
                        path = lib.path(parts[2],parts[3])
                        kind = {".pdf":"application/pdf",".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",".webp":"image/webp",".gif":"image/gif",".bmp":"image/bmp"}[path.suffix.lower()]
                        data = path.read_bytes()
                elif len(parts)>=3 and parts[1]=="editor":
                    folder=(ASSETS/"editor").resolve()
                    path=folder.joinpath(*parts[2:]).resolve()
                    if not path.is_relative_to(folder) or not path.is_file():
                        raise ValueError()
                    data=path.read_bytes()
                    kind={".js":"text/javascript",".css":"text/css",".woff2":"font/woff2"}.get(path.suffix,"application/octet-stream")
                elif len(parts)<=2:
                    path = ASSETS/(parts[1] if len(parts)==2 else "index.html")
                    if path.resolve().parent != ASSETS.resolve():
                        raise ValueError()
                    data = path.read_bytes()
                    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                else:
                    raise ValueError()
                self.send(data,kind)
            except (ValueError,OSError,KeyError):
                self.send(b"","text/plain",404)

        def do_POST(self):
            if self.path!="/"+TOKEN+"/api" or self.headers.get("X-Atlas")!="desktop" or self.headers.get("Origin")!=self.server.origin:
                return self.send(b"","text/plain",403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0<size<=32*1024*1024:
                    raise ValueError("清单过大。")
                a = json.loads(self.rfile.read(size))
                with lib.lock:
                    value = dispatch(lib,a.pop("op"),a)
                self.send(json.dumps(value,ensure_ascii=False).encode(),"application/json")
            except Exception as e:
                self.send(json.dumps(str(e),ensure_ascii=False).encode(),"application/json",400)
    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server.origin = "http://127.0.0.1:"+str(server.server_port)
    return server


def acquire_or_show(guard,channel):
    key = channel+".Window"
    prop = ctypes.windll.user32.GetPropW
    prop.argtypes = [ctypes.c_void_p,ctypes.c_wchar_p]
    prop.restype = ctypes.c_void_p
    message = win32gui.RegisterWindowMessage(channel)
    deadline = time.monotonic()+30
    while True:
        guard.seek(0)
        try:
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            return True
        except OSError as exc:
            if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                raise
        matches = []
        win32gui.EnumWindows(lambda hwnd,_: matches.append(hwnd) if prop(hwnd,key) else None,None)
        for hwnd in matches:
            try:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
                win32gui.PostMessage(hwnd,message,0,0)
                return False
            except win32gui.error:
                pass  # The previous window can disappear while the app is exiting.
        if time.monotonic()>=deadline:
            raise RuntimeError("工作台启动超时。请检查系统托盘中的 Sztuer，或在任务管理器中查看旧版是否仍在运行。")
        time.sleep(.1)


def main():
    HOME.mkdir(parents=True,exist_ok=True)
    guard = (HOME/"desktop.lock").open("a+b")
    channel = "Sztuer.Show."+hashlib.sha256(os.path.normcase(str(HOME.resolve())).encode()).hexdigest()
    if not acquire_or_show(guard,channel):
        guard.close()
        return
    lib = Library(HOME/"Projects")
    lib.history=History(lib)
    lib.bridge=Bridge(lib)
    if lib.rows("select 1 from chatgpt_links limit 1"):
        try:
            lib.bridge.listen()
        except OSError:
            pass  # The connection settings allow retrying if the port was busy.
    server = make_server(lib)
    url = server.origin+"/"+TOKEN+"/"
    runtime = Path(__file__).parent/"native"/"bin"/"AtlasWindow.exe"
    threading.Thread(target=server.serve_forever,daemon=True).start()
    root = tk.Tk()
    root.withdraw()
    process = subprocess.Popen([str(runtime),url,str(HOME/"WebView"),str(ASSETS/"sztuer.png"),channel])
    def poll():
        if process.poll() is not None:
            root.quit()
            return
        while not requests.empty():
            kind,kw,event,result = requests.get()
            try:
                if kind=="clipboardImage":
                    from graph_png import put_clipboard_image
                    put_clipboard_image(root.winfo_id(),**kw)
                    result["value"]=True
                    continue
                root.attributes("-topmost",True)
                select = {"files":filedialog.askopenfilenames,"image":filedialog.askopenfilename,"directory":filedialog.askdirectory,"save":filedialog.asksaveasfilename}[kind]
                result["value"] = select(parent=root,**kw)
            except Exception as error:
                result["error"] = str(error)
            finally:
                event.set()
        root.after(100,poll)
    root.after(100,poll)
    root.mainloop()
    server.shutdown()
    server.server_close()
    root.destroy()
    lib.db.close()
    guard.close()

if __name__=="__main__":
    try:
        main()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(0,str(error),"Sztuer · 启动失败",16)

