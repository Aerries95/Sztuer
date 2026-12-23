"""Project-scoped Streamable HTTP MCP endpoint for the private tunnel."""
import hashlib
import json
import secrets
import flow_agent
from project_activity import event
import threading
import uuid
import re
import unicodedata
from collections import defaultdict
from pathlib import PurePosixPath
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from graph_ops import balanced_positions


def reply(value):
    return {"content":[{"type":"text","text":value}]}


def binding_plan(lib,p,nodes):
    """Resolve project-local references once for the entire write."""
    def key(value):
        return unicodedata.normalize("NFKC",value).strip().casefold()

    files=lib.state(p)["files"]
    index={f["id"]:f for f in files}
    names=defaultdict(set)
    paths=defaultdict(set)
    for f in files:
        if f["dir"] or f["hidden"] or f["inTrash"] or "modified" not in f:
            continue
        parts=[f["name"]]
        parent=f["parent"]
        while parent:
            folder=index[parent]
            parts.append(folder["name"])
            parent=folder["parent"]
        paths[key("/".join(reversed(parts)))].add(f["id"])
        for name in (f["name"],PurePosixPath(f["name"]).stem):
            names[key(name)].add(f["id"])

    pairs=set()
    ambiguous=0
    for node_id,item in nodes:
        if "file_paths" in item:
            refs=item["file_paths"]
            if not isinstance(refs,list) or len(refs)>100:
                raise ValueError("每个节点最多可指定 100 个项目内相对路径。")
            for ref in refs:
                if not isinstance(ref,str):
                    raise ValueError("文件路径必须是文本。")
                matches=paths.get(key(ref.replace("\\","/")),set())
                if len(matches)!=1:
                    raise ValueError("指定的文件路径未匹配到唯一可见文件，请核对项目内相对路径。")
                pairs.add((node_id,next(iter(matches))))
            continue
        title=key(item["title"])
        matches=paths.get(title,set()) or names.get(title,set())
        if not matches:
            matches=set().union(*(names.get(key(part),set()) for part in re.split(r"[·•|｜]",title)))
        if len(matches)==1:
            pairs.add((node_id,next(iter(matches))))
        elif matches:
            ambiguous+=1
    return pairs,ambiguous


class Bridge:
    def __init__(self,lib):
        self.lib=lib
        self.server=None
        self.versions={}
        lib.db.executescript("""
            create table if not exists chatgpt_links(p text primary key,token text unique);
            create table if not exists chatgpt_writes(p text,request text,digest text,count integer,primary key(p,request));
        """)
        if "read_outline" not in {r[1] for r in lib.db.execute("pragma table_info(chatgpt_links)")}:
            lib.db.execute("alter table chatgpt_links add column read_outline integer not null default 0")

        if "flow" not in {r[1] for r in lib.db.execute("pragma table_info(chatgpt_links)")}:
            lib.db.execute("alter table chatgpt_links add column flow integer not null default 0")

    def allow_flow(self,p,enabled):
        with self.lib.db:
            if not self.lib.db.execute("update chatgpt_links set flow=? where p=?",(enabled,p)).rowcount:
                raise ValueError("请先启用项目 MCP。")
        return self.info(p)

    def info(self,p):
        rows=self.lib.rows("select token,read_outline,flow from chatgpt_links where p=?",(p,))
        return {"endpoint":"http://127.0.0.1:49731/mcp/"+rows[0]["token"] if rows else "",
                "flow":bool(rows and rows[0]["flow"]),"readOutline":bool(rows and rows[0]["read_outline"]),"revision":self.versions.get(p,0)}

    def allow_outline(self,p,enabled):
        with self.lib.db:
            if not self.lib.db.execute("update chatgpt_links set read_outline=? where p=?",(enabled,p)).rowcount:
                raise ValueError("请先启用此项目的 MCP 连接。")
        return self.info(p)

    def configure(self,p,enable):
        if enable:
            self.listen()
        with self.lib.db:
            if enable:
                self.lib.db.execute("insert or ignore into chatgpt_links(p,token) values(?,?)",(p,secrets.token_urlsafe(32)))
            else:
                self.lib.db.execute("delete from chatgpt_links where p=?",(p,))
        return self.info(p)

    def listen(self):
        if self.server:
            return
        bridge=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                if self.headers.get("Origin") or not self.path.startswith("/mcp/"):
                    return self.send_error(403)
                try:
                    size=int(self.headers.get("Content-Length",0))
                    if not 0<size<=262144:
                        return self.send_error(413)
                    self.connection.settimeout(10)
                    msg=json.loads(self.rfile.read(size))
                    if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0":
                        return self.send_error(400)
                    with bridge.lib.lock:
                        rows=bridge.lib.rows("select p from chatgpt_links where token=? and p not in (select id from removed_projects)",(self.path[5:],))
                        if not rows:
                            return self.send_error(404)
                        if "id" not in msg:
                            self.send_response(202);self.end_headers();return
                        result=bridge.rpc(rows[0]["p"],msg)
                    body=json.dumps(dict(jsonrpc="2.0",id=msg["id"],**result),ensure_ascii=False).encode()
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Content-Length",str(len(body)))
                    self.end_headers();self.wfile.write(body)
                except (ValueError,TypeError):
                    self.send_error(400)

            def do_GET(self):
                self.send_error(405)
        self.server=ThreadingHTTPServer(("127.0.0.1",49731),Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def rpc(self,p,msg):
        method=msg.get("method")
        if method=="initialize":
            return {"result":{"protocolVersion":"2025-03-26","capabilities":{"tools":{}},
                              "serverInfo":{"name":"Sztuer","version":"1.2.0"}}}
        if method=="ping":
            return {"result":{}}
        if method=="tools/list":
            empty={"type":"object","properties":{},"additionalProperties":False}
            item={"type":"object","required":["title"],"properties":{"title":{"type":"string","maxLength":100},
                  "kind":{"type":"string","enum":["idea","task"]},"note":{"type":"string","maxLength":4000},"parent":{"type":["integer","null"],"description":"Index of an earlier node, zero based."}},"additionalProperties":False}
            item["properties"]["file_paths"]={"type":"array","maxItems":100,"items":{"type":"string"},"description":"Optional exact project-relative file paths. Omit to match the title or part code automatically."}
            schema={"type":"object","required":["request_id","nodes"],"properties":{"request_id":{"type":"string","description":"Unique ID for this write; reuse on retry.","maxLength":128},
                    "nodes":{"type":"array","minItems":1,"maxItems":100,"items":item}},"additionalProperties":False}
            allowed=self.info(p)["readOutline"]
            if allowed:
                schema["properties"]["parent_node_id"]={"type":"string","description":"Existing destination from get_outline. Attach all new roots here. Ask which branch when titles are ambiguous."}
            tools=[{"name":"get_project","description":"Return the name of the linked Sztuer project.","inputSchema":empty,"annotations":{"readOnlyHint":True}},
                    {"name":"append_discussion","description":"After the user confirms the outline and destination, append the discussion as a tree in the linked project.",
                     "inputSchema":schema,"annotations":{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False}}]
            if allowed:
                tools.append({"name":"get_outline","description":"List existing node IDs, titles and parent IDs in this project.","inputSchema":empty,"annotations":{"readOnlyHint":True,"openWorldHint":False}})
                tools.append({"name":"bind_project_files","description":"Match existing nodes to visible project files by title or part code. Omit node_id for the whole project, or provide file_paths for one node.",
                              "inputSchema":{"type":"object","properties":{"node_id":{"type":"string"},"file_paths":item["properties"]["file_paths"]},"additionalProperties":False},
                              "annotations":{"destructiveHint":False,"idempotentHint":True,"openWorldHint":False}})
            if self.info(p)["flow"]:
                tools.append(flow_agent.TOOL)
            return {"result":{"tools":tools}}
        if method!="tools/call":
            return {"error":{"code":-32601,"message":"Method not found"}}
        params=msg.get("params") or {}
        if not isinstance(params,dict):
            return {"error":{"code":-32602,"message":"Invalid params"}}
        if params.get("name")=="get_project":
            return {"result":reply(self.lib.project(p)["name"])}
        if params.get("name")=="get_outline":
            if not self.info(p)["readOutline"]:
                return {"result":dict(reply("当前项目尚未授权读取导图。"),isError=True)}
            rows=self.lib.rows("select id,title,parent,kind from nodes where p=? order by rowid",(p,))
            index={n["id"]:n for n in rows}
            for n in rows:
                n.update(dependencies=[],relations=[])
            for e in self.lib.rows("select src,dst from edges where p=?",(p,)):
                index[e["dst"]]["dependencies"].append(e["src"])
            for e in self.lib.rows("select src,dst,label from relations where p=?",(p,)):
                index[e["src"]]["relations"].append(e)
            return {"result":reply(json.dumps(rows,ensure_ascii=False))}
        try:
            if params.get("name")=="flowchart":
                info=self.info(p)
                args=params.get("arguments",{})
                if not info["flow"] or not isinstance(args,dict):
                    raise ValueError("请先授权 MCP 访问当前项目的流程图。")
                result=flow_agent.execute(self.lib,p,args,info["readOutline"])
                if args["action"] not in ("list","read"):
                    self.versions[p]=self.versions.get(p,0)+1
                return {"result":reply(json.dumps(result,ensure_ascii=False))}
            if params.get("name")=="bind_project_files":
                if not self.info(p)["readOutline"]:
                    raise ValueError("请先允许 MCP 读取节点名称和层级。")
                args=params.get("arguments",{})
                if not isinstance(args,dict) or set(args)-{"node_id","file_paths"} or ("node_id" in args and not isinstance(args["node_id"],str)):
                    raise ValueError("节点参数无效。")
                if "file_paths" in args and not args.get("node_id"):
                    raise ValueError("指定文件时请选择一个节点。")
                before=self.lib.history.graph(p)
                rows=[self.lib.node(p,args["node_id"])] if "node_id" in args else before["nodes"]
                pairs,ambiguous=binding_plan(self.lib,p,((r["id"],dict(r,**args)) for r in rows))
                pairs.difference_update((b["n"],b["f"]) for b in before["binds"])
                if pairs:
                    with self.lib.db:
                        self.lib.db.executemany("insert into binds values(?,?)",pairs)
                        self.lib.history.record(p,"undo","MCP 绑定项目文件",before)
                    self.versions[p]=self.versions.get(p,0)+1
                    event(self.lib,p,"MCP 绑定项目文件",[f"{len(pairs)} 个文件关联"])
                return {"result":reply(f"新增 {len(pairs)} 个文件关联，跳过 {ambiguous} 个匹配不唯一的节点。")}
            if params.get("name")!="append_discussion":
                return {"error":{"code":-32602,"message":"Unknown tool"}}
            return {"result":reply(self.append(p,params.get("arguments")))}
        except ValueError as exc:
            return {"result":dict(reply(str(exc)),isError=True)}

    def append(self,p,args):
        if not isinstance(args,dict):
            raise ValueError("缺少节点。")
        req=args.get("request_id");items=args.get("nodes")
        if not isinstance(req,str) or not 1<=len(req.strip())<=128 or not isinstance(items,list) or not 1<=len(items)<=100:
            raise ValueError("请输入请求编号和 1 至 100 个节点。")
        parents={};ids=[]
        for i,item in enumerate(items):
            if not isinstance(item,dict):
                raise ValueError("节点格式无效。")
            title=item.get("title");note=item.get("note","");parent=item.get("parent")
            if not isinstance(title,str) or not 1<=len(title.strip())<=100 or not isinstance(note,str) or len(note)>4000:
                raise ValueError("请检查节点名称与说明长度。")
            if parent is not None and (type(parent)!=int or not 0<=parent<i):
                raise ValueError("父节点必须位于子节点之前。")
            parents[i]=parent;ids.append(uuid.uuid4().hex)
        anchor=args.get("parent_node_id")
        if "parent_node_id" in args and (not isinstance(anchor,str) or not anchor or not self.info(p)["readOutline"]):
            raise ValueError("请启用导图读取权限并选择有效的目标节点。")
        digest=hashlib.sha256(json.dumps([anchor,items] if anchor else items,sort_keys=True).encode()).hexdigest()
        lib=self.lib
        prior=lib.rows("select digest from chatgpt_writes where p=? and request=?",(p,req))
        if prior:
            if digest!=prior[0]["digest"]:
                raise ValueError("请求编号已用于不同内容。")
            return "这次讨论已写入过。"
        before=lib.history.graph(p)
        existing=before["nodes"]
        target=lib.node(p,anchor) if anchor else None
        positions=balanced_positions(parents,target["x"]+280 if target else max((n["x"]+300 for n in existing),default=0))
        if target:
            offset=target["y"]
            # Reserve a band below existing nodes in the columns occupied by this branch.
            left=min(x for x,y in positions.values());right=max(x for x,y in positions.values())
            occupied=[n["y"] for n in existing if left-220<n["x"]<right+220]
            if occupied:
                offset=max(offset,max(occupied)+210-min(y for x,y in positions.values()))
            positions={i:(x,y+offset) for i,(x,y) in positions.items()}
        pairs,ambiguous=binding_plan(lib,p,zip(ids,items))
        with lib.db:
            lib.db.executemany("insert into nodes(id,p,parent,title,status,x,y,note,kind) values(?,?,?,?,?,?,?,?,?)",
                [(ids[i],p,ids[parents[i]] if parents[i] is not None else anchor,item["title"].strip(),"待开始",*positions[i],item.get("note",""),"idea" if item.get("kind")=="idea" else "task") for i,item in enumerate(items)])
            lib.db.executemany("insert into binds values(?,?)",pairs)
            lib.history.record(p,"undo","写入 MCP 讨论",before)
            lib.db.execute("insert into chatgpt_writes values(?,?,?,?)",(p,req,digest,len(items)))
        self.versions[p]=self.versions.get(p,0)+1
        event(lib,p,"MCP 写入讨论",[item["title"] for item in items])
        return f"已向「{lib.project(p)['name']}」追加 {len(items)} 个节点，绑定 {len(pairs)} 个文件关联，跳过 {ambiguous} 个匹配不唯一的节点。"
