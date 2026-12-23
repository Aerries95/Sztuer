"""Exercise the project lifecycle in an isolated library and verify the rendered UI."""
import hashlib
import sys
import tempfile
import threading
import zipfile
import subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
import app
from library import Library,native_hide
import assistant_ops
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    lib=Library(root/"projects")
    s=app.dispatch(lib,"init",{})
    p=s["p"]
    f=next(f for f in s["files"] if f["name"]=="调研笔记.txt")
    n=next(b["n"] for b in s["binds"] if b["f"]==f["id"])
    folder=lib.folder(p,None,"测试隐藏")
    lib.relocate(p,f["id"],"move",folder,"测试.txt")
    native_hide(lib.path(p,folder),True)
    assert all(e["id"]!=f["id"] for e in lib.manifest(p,"visible"))
    assert any(e["id"]==f["id"] for e in lib.manifest(p,"hidden"))
    lib.relocate(p,folder,"trash")
    assert all(e["id"]!=f["id"] for e in lib.manifest(p,"all"))
    lib.relocate(p,folder,"restore")
    assert lib.path(p,f["id"]).is_file() and dict(n=n,f=f["id"]) in lib.state(p)["binds"]
    for fmt in ("zip","7z","folder"):
        dest=root/("export."+fmt)
        lib.export(p,"hidden",fmt,dest,lib.manifest(p,"hidden"))
        unpack=root/("unpack-"+fmt)
        if fmt in ("zip","7z"):
            unpack.mkdir()
            subprocess.run(["tar","-xf",str(dest),"-C",str(unpack)],check=True)
        else:
            unpack=dest
        check=hashlib.md5((unpack/"测试隐藏"/"测试.txt").read_bytes()).hexdigest()
        assert check in (unpack/"MD5SUMS.txt").read_text(encoding="utf8")
        assert len(list(unpack.rglob("*")))==3
    lib.relocate(p,f["id"],"move",f["parent"],f["name"])
    lib.relocate(p,folder,"trash")
    server=app.make_server(lib)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            page=browser.new_page(viewport={"width":1440,"height":860})
            page.set_default_timeout(6500)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(server.origin+"/"+app.TOKEN+"/")
            page.locator(".node").first.wait_for()
            original=lib.history.graph(p)
            arrange=page.get_by_role("button",name="自动整理导图",exact=True)
            arrange.click()
            page.get_by_text("导图已整理",exact=True).wait_for()
            layout=lib.history.graph(p)
            assert layout["nodes"]!=original["nodes"]
            assert all(layout[k]==original[k] for k in ("edges","binds","shortcuts"))
            positions={n["id"]:(n["x"],n["y"]) for n in layout["nodes"]}
            assert all(positions[n["parent"]][0]<n["x"] for n in layout["nodes"] if n["parent"])
            with page.expect_response(lambda r:r.request.method=="POST" and r.request.post_data_json.get("op")=="arrangeCanvas"):
                arrange.click()
            assert lib.history.graph(p)==layout
            page.keyboard.press("Control+z")
            page.get_by_text("已撤销",exact=True).wait_for()
            assert lib.history.graph(p)==original
            assert page.locator(".node").count()==5
            page.get_by_role("button",name="折叠分支",exact=True).first.click()
            assert page.locator(".node").count()==1
            png=root/"完整导图.png"
            with patch("app.dialog",return_value=str(png)):
                page.get_by_role("button",name="导出完整导图为 PNG").click()
                page.get_by_text("导图已导出为 PNG",exact=True).wait_for()
            from PIL import Image
            with Image.open(png) as graph:
                assert graph.format=="PNG" and graph.width>1400
                graph.verify()
            with patch("app.dialog",return_value=True) as clipboard:
                page.get_by_role("button",name="复制导图到剪贴板").click()
                page.get_by_text("导图已复制到剪贴板",exact=True).wait_for()
                assert clipboard.call_args.args==("clipboardImage",)
                assert clipboard.call_args.kwargs["png"]==png.read_bytes()
                assert clipboard.call_args.kwargs["dib"][:4]==(40).to_bytes(4,"little")
            page.get_by_role("button",name="展开分支",exact=True).click()
            assert page.locator(".node").count()==5
            edge=page.locator("#board .wire path").first
            edge.dispatch_event("contextmenu",{"clientX":500,"clientY":300})
            page.get_by_role("menuitem",name="解除父级").click()
            page.locator('#board .wire path[data-type="branch"]').nth(3).wait_for(state="detached")
            assert page.locator('#board .wire path[data-type="dependency"]').count()==1
            page.keyboard.press("Control+z")
            page.locator('#board .wire path[data-type="branch"]').nth(3).wait_for(state="attached")
            middle=page.locator(".node").filter(has_text="海岸主视觉").bounding_box()
            lower=page.locator(".node").filter(has_text="色彩研究").bounding_box()
            def marquee():
                page.mouse.move(middle["x"]-8,middle["y"]+40)
                page.mouse.down()
                page.mouse.move(lower["x"]+55,lower["y"]+50,steps=8)
                page.mouse.up()
                assert page.locator(".node.chosen").count()==2
            def positions():
                return {n["id"]:(n["x"],n["y"]) for n in lib.state(p)["nodes"]}
            marquee()
            chosen=page.locator(".node.chosen").evaluate_all("els=>els.map(e=>e.dataset.node)")
            old=positions()
            page.mouse.move(middle["x"]+40,middle["y"]+24)
            page.mouse.down()
            page.mouse.move(middle["x"]+65,middle["y"]+44,steps=5)
            with page.expect_response(lambda r:r.url.endswith("/api")):
                page.mouse.up()
            page.get_by_role("button",name="撤销：移动节点",exact=True).wait_for()
            moved=positions()
            deltas={(x-old[k][0],y-old[k][1]) for k,(x,y) in moved.items() if k in chosen}
            assert len(deltas)==1 and (0,0) not in deltas
            assert all(moved[k]==old[k] for k in old if k not in chosen)
            page.keyboard.press("Control+z")
            page.locator(".node.chosen").first.wait_for(state="detached")
            assert positions()==old
            marquee()
            before=lib.state(p)
            page.keyboard.press("Delete")
            page.locator(".node").nth(3).wait_for(state="detached")
            remaining=lib.state(p)["nodes"]
            root_node=next(n for n in before["nodes"] if not n["parent"])
            assert len(remaining)==3 and all(n["parent"]==root_node["id"] for n in remaining if n["id"]!=root_node["id"])
            page.keyboard.press("Control+z")
            page.locator(".node").nth(4).wait_for()
            restored=lib.state(p)
            for key in ("nodes","edges","binds"):
                assert sorted(restored[key],key=str)==sorted(before[key],key=str)
            folder_row=page.locator('.tree-row').filter(has_text="视觉素材").first
            folder_id=folder_row.get_attribute("data-file")
            with patch("app.os.startfile") as opened_folder:
                folder_row.click(button="right")
                with page.expect_response(lambda r:r.request.method=="POST" and r.request.post_data_json.get("op")=="openFile"):
                    page.get_by_role("menuitem",name="在资源管理器中打开").click()
                opened_folder.assert_called_once_with(lib.path(p,folder_id))
            with patch("app.os.startfile") as opened:
                with page.expect_response(lambda r:r.request.method=="POST" and r.request.post_data_json.get("op")=="openFile"):
                    page.locator('[data-file="'+f["id"]+'"] span').first.dblclick()
                opened.assert_called_once_with(lib.path(p,f["id"]))
            page.keyboard.press("Escape")
            folder_row.drag_to(page.locator("#board"),target_position={"x":45,"y":225})
            page.locator('.node strong').filter(has_text="视觉素材").wait_for()
            page.locator('.node strong').filter(has_text="视觉素材").click()
            page.get_by_role("button",name="展开或折叠关联目录").click()
            pin=page.get_by_role("button",name="固定到节点旁 潮汐色谱.png",exact=True)
            pin.click()
            shortcut=page.get_by_role("button",name="打开 潮汐色谱.png",exact=True)
            shortcut.wait_for()
            with patch("app.os.startfile") as opened:
                with page.expect_response(lambda r:r.request.method=="POST" and r.request.post_data_json.get("op")=="openFile"):
                    shortcut.click()
                opened.assert_called_once()
                assert opened.call_args.args[0].name=="潮汐色谱.png"
            page.keyboard.press("Escape")
            shortcut.wait_for(state="hidden")
            page.keyboard.press("Control+z")
            page.locator(".node-shortcuts").wait_for(state="detached")
            page.keyboard.press("Control+z")
            page.locator('.node strong').filter(has_text="视觉素材").wait_for(state="detached")
            page.locator("#linkMode").select_option("dependency")
            left=page.locator(".node").first.locator(".port.right")
            right=page.locator(".node").last.locator(".port.left")
            left.hover()
            start=left.bounding_box()
            end=right.bounding_box()
            page.mouse.move(start["x"]+12,start["y"]+13)
            page.mouse.down()
            page.mouse.move(end["x"]+12,end["y"]+13,steps=8)
            page.mouse.up()
            page.locator(".wire path").nth(4).wait_for(state="attached")
            page.keyboard.press("Control+z")
            page.locator(".wire path").nth(4).wait_for(state="detached")
            page.locator('[data-act="directoryMap"]').click()
            generated=page.locator('[data-node^="dir-"]')
            generated.first.wait_for()
            count=generated.count()
            assert count==1+sum(f["dir"] for f in lib.state(p)["files"] if not f["hidden"] and not f["inTrash"])
            with page.expect_response(lambda r:r.url.endswith("/api")):
                page.locator('[data-act="directoryMap"]').click()
            assert generated.count()==count
            page.keyboard.press("Control+z")
            generated.first.wait_for(state="detached")
            page.get_by_role("button",name="项目助手",exact=True).click()
            page.locator("#agentPrompt").fill("汇总项目进度")
            page.locator('[data-act="closeAssistant"]').click()
            page.locator(".node").first.click()
            page.keyboard.press("Delete")
            page.locator(".node").nth(4).wait_for(state="detached")
            page.keyboard.press("Control+z")
            page.locator(".node").nth(4).wait_for()
            page.wait_for_function("Array.from(document.images).every(i=>i.complete&&i.naturalWidth)")
            page.screenshot(path=str(Path(tempfile.gettempdir())/"isle-atlas-preview.png"))
            page.get_by_text("创作简报.md",exact=True).first.click()
            hide=page.get_by_role("button",name="隐藏「调研笔记.txt」",exact=True)
            page.evaluate("window.originalWorld=document.querySelector('.world'); window.originalRow=document.querySelector('.tree-row')")
            hide.click()
            page.locator('.tree-row').filter(has_text="调研笔记.txt").wait_for(state="hidden")
            page.get_by_role("button",name="显示隐藏项",exact=True).click()
            page.get_by_role("button",name="显示「调研笔记.txt」",exact=True).click()
            hide.wait_for()
            page.get_by_role("button",name="已显示隐藏项",exact=True).click()
            assert page.evaluate("originalWorld===document.querySelector('.world') && originalRow===document.querySelector('.tree-row')")
            assert page.locator("#inspector h2").inner_text()=="创作简报.md"
            page.locator("#note").fill("已校对")
            page.get_by_role("button",name="收纳详情").click()
            page.get_by_role("button",name="收纳文件树").click()
            page.get_by_role("button",name="展开文件树").click()
            page.get_by_role("button",name="展开详情").click()
            assert page.locator("#note").input_value()=="已校对"
            page.locator('[data-act="saveNote"]').click()
            page.get_by_text("备注已保存",exact=True).wait_for()
            page.get_by_role("button",name="关闭详情").click()
            page.locator('[data-act="settings"]').click()
            page.locator('[data-tab="versions"]').click()
            page.locator('[data-act="backup"]').click()
            page.locator("#name").fill("交付版本")
            page.locator("button[type=submit]").click()
            page.locator('[data-act="rollback"]').wait_for()
            page.locator('[data-act="closeModal"]').first.click()
            note_row=page.locator('.tree-row').filter(has_text="调研笔记.txt").last
            note_row.click(button="right")
            page.get_by_role("menuitem",name="重命名").wait_for()
            page.keyboard.press("Escape")
            note_row.drag_to(page.locator('[data-act="recycle"]'))
            note_row.wait_for(state="detached")
            with page.expect_response(lambda r:r.request.method=="POST" and r.request.post_data_json.get("op")=="undo") as undo_response:
                page.keyboard.press("Control+z")
            assert undo_response.value.ok,undo_response.value.text()
            note_row.wait_for()
            page.locator('[data-act="settings"]').click()
            page.locator('[data-tab="versions"]').click()
            page.locator('[data-act="rollback"]').click()
            page.locator("button[type=submit]").click()
            note_row.wait_for()
            page.locator("#modal").wait_for(state="hidden")
            page.locator("[data-file]").filter(has_text="调研笔记.txt").last.drag_to(page.locator(".node").filter(has_text="归档交付"))
            page.locator(".node").filter(has_text="归档交付").click()
            page.locator('#inspector [data-openf]').filter(has_text="调研笔记.txt").wait_for()
            page.locator('#status [data-value="完成"]').click()
            page.locator(".node.chosen .status").filter(has_text="完成").wait_for()
            page.get_by_role("button",name="关闭详情").click()
            page.locator('[data-act="export"]').click()
            page.locator("#mode").select_option("hidden")
            page.get_by_text("无匹配项").wait_for()
            page.get_by_role("button",name="关闭",exact=True).click()
            page.locator('[data-act="projects"]').click()
            page.locator('[data-act="create"]').click()
            page.locator("#name").fill("空白项目")
            page.locator("button[type=submit]").click()
            page.locator(".board-empty").wait_for()
            page.locator('#heading [data-act="newNode"]').click()
            page.locator("#mindInput").fill("初始想法")
            page.locator("#mindInput").press("Enter")
            page.locator('[data-edit-node="title"]').dblclick()
            title=page.get_by_role("textbox",name="节点名称")
            title.fill("开始")
            title.press("Enter")
            page.locator(".node strong").get_by_text("开始",exact=True).or_(page.locator(".node strong").filter(has_text="开始")).first.wait_for()
            page.get_by_role("button",name="新建文件",exact=True).click()
            name_input=page.get_by_role("textbox",name="新文件名")
            name_input.fill("设计笔记.txt")
            name_input.press("Enter")
            created=page.locator(".tree-row.selected").filter(has_text="设计笔记.txt")
            created.wait_for()
            page.keyboard.press("Delete")
            created.wait_for(state="detached")
            page.keyboard.press("Control+z")
            page.locator(".tree-row").filter(has_text="设计笔记.txt").wait_for()
            page.locator('[data-act="theme"]').click()
            page.reload()
            page.wait_for_selector("body.dark")
            assert page.locator(".node").count()==1
            for w,h in [(1024,650),(600,700)]:
                page.set_viewport_size(dict(width=w,height=h))
                assert page.evaluate("document.body.scrollWidth<=innerWidth")
            assert not errors,errors
            page.set_viewport_size(dict(width=1440,height=860))
            page.get_by_role("button",name="我的项目",exact=True).click()
            page.get_by_role("button",name="删除项目 空白项目",exact=True).click()
            page.locator("#modal").get_by_role("button",name="删除",exact=True).click()
            page.get_by_text("项目已移入回收站",exact=True).wait_for()
            page.get_by_role("button",name="我的项目",exact=True).click()
            page.get_by_role("button",name="项目回收站",exact=True).click()
            page.get_by_role("button",name="恢复",exact=True).click()
            page.locator(".node strong").filter(has_text="开始").wait_for()
            page.locator(".tree-row").filter(has_text="设计笔记.txt").wait_for()
            browser.close()
    finally:
        server.shutdown()
        lib.db.close()
print("PASS: lifecycle, hidden inheritance, restore, manifest, ZIP/7z/folder checksums, browser workflows and responsive layout")

with tempfile.TemporaryDirectory() as tmp:
    lib=Library(Path(tmp)/"projects")
    p=lib.create("导图目录测试")
    root=lib.folder(p,None,"素材")
    parent=lib.edit_node(p,dict(title="测试",status="待开始",x=0,y=0,parent=None))
    child=lib.edit_node(p,dict(title="结果",status="待开始",x=280,y=0,parent=parent))
    target=assistant_ops.ensure_node_folders(lib,p,[child])
    assert lib.file(p,target[parent])["name"]=="测试"
    assert lib.file(p,target[child])["name"]=="结果"
    assert lib.file(p,target[child])["parent"]==target[parent]
    expected={n:f for n,f in target.items() if f}
    assert {b["n"]:b["f"] for b in lib.state(p)["binds"]}==expected
    reused=assistant_ops.ensure_node_folders(lib,p,[parent,child])
    assert reused==target and len([f for f in lib.state(p)["files"] if f["dir"]])==3
    ctx=assistant_ops.context(lib,p)
    assert assistant_ops.validate(ctx,{"reply":"已按节点结构整理目录。","actions":[
        {"type":"nodeFolder","node":child},
        {"type":"rename","file":target[child],"name":"测试结果"},
        {"type":"bind","node":parent,"file":root},
        {"type":"move","file":target[child],"node":parent}
    ]})["actions"][0]["node"]==child
    source=Path(tmp)/"样稿.txt"
    source.write_text("样稿",encoding="utf8")
    imported=app.dispatch(lib,"importDrop",dict(p=p,parent=root,paths=[str(source)]))
    fid=next(f["id"] for f in imported["files"] if f["name"]==source.name)
    assert Path(app.dispatch(lib,"dragPath",dict(p=p,f=fid))).read_bytes()==source.read_bytes()
    proposal=assistant_ops.validate(assistant_ops.context(lib,p),dict(reply="整理",actions=[
        dict(type="move",file=fid,node=child),dict(type="rename",file=fid,name="定稿.txt"),dict(type="bind",node=child,file=fid)]))
    app.dispatch(lib,"applyPlan",dict(p=p,proposal=proposal))
    assert lib.path(p,fid)==lib.path(p,target[child])/"定稿.txt"
    assert dict(n=child,f=fid) in lib.state(p)["binds"]
    app.dispatch(lib,"undo",dict(p=p))
    assert lib.path(p,fid)==lib.path(p,root)/source.name
    assert dict(n=child,f=fid) not in lib.state(p)["binds"]
    source2=Path(tmp)/"外部图像.png"
    source2.write_bytes((app.ASSETS/"潮汐色谱.png").read_bytes())
    app.dispatch(lib,"importDrop",dict(p=p,n=child,parent=target[child],paths=[str(source2)]))
    image_id=next(v["id"] for v in lib.state(p)["files"] if v["name"]==source2.name)
    state=app.dispatch(lib,"dropNode",dict(p=p,f=image_id,x=123,y=20))
    assert any(n["preview_file"]==image_id for n in state["nodes"])
    dest=lib.path(p,image_id).with_name("改名.png")
    lib.path(p,image_id).rename(dest)
    lib.refresh(p)
    assert lib.path(p,image_id)==dest and lib.file(p,image_id)["parent"]==target[child]
    lib.db.close()
print("PASS: assistant creates nested folders for nodes, reuses existing folders, validates directory and file actions")

# Exercise the prompt payload and the same proposal/apply entry points as the assistant dock.
from io import BytesIO
import json
import os
with tempfile.TemporaryDirectory() as tmp:
    lib=Library(Path(tmp)/"projects")
    try:
        initial=app.dispatch(lib,"init",{})
        p=initial["p"]
        folder=lib.folder(p,None,"03_偏心牵线")
        sub=lib.folder(p,folder,"偏心轮毂")
        part=lib.new_file(p,sub,"ECC_HUB.prt")
        nid=lib.edit_node(p,dict(title="偏心轮毂 · ECC_HUB",status="待开始",x=0,y=0))
        outside=lib.new_file(p,None,"其他装配.prt")
        def respond(req,timeout):
            msg=json.loads(json.loads(req.data)["messages"][-1]["content"])
            ctx=msg["project_data"]
            assert ctx["scope"]["id"]==folder
            assert {f["id"] for f in ctx["files"]}=={folder,sub,part}
            assert any(n["id"]==nid for n in ctx["nodes"])
            actions=[dict(type="bind",node=nid,file=f) for f in (sub,part,part)]
            reply=dict(reply="已生成关联方案。",actions=actions)
            return BytesIO(json.dumps({"choices":[{"message":{"content":json.dumps(reply)}}]}).encode())
        args=dict(p=p,prompt="给这个目录的对应文件夹都关联在对应节点上",scope=folder)
        with patch.dict(os.environ,DEEPSEEK_API_KEY="test"),patch("assistant_ops.urllib.request.urlopen",side_effect=respond):
            proposal=app.dispatch(lib,"plan",args)
            assert len(proposal["actions"])==2
            assert not lib.rows("select 1 from binds where n=?",(nid,))
            app.dispatch(lib,"applyPlan",dict(p=p,proposal=proposal))
            assert app.dispatch(lib,"plan",args)["actions"]==[]
        assert {r["f"] for r in lib.rows("select f from binds where n=?",(nid,))}=={part,sub}
        app.dispatch(lib,"undo",dict(p=p))
        assert not lib.rows("select 1 from binds where n=?",(nid,))
    finally:
        lib.db.close()
print("PASS: scoped assistant sees nested CAD files, folders and nodes, previews bindings, applies and undoes them")

with tempfile.TemporaryDirectory() as tmp:
    lib=Library(Path(tmp)/"projects")
    try:
        initial=app.dispatch(lib,"init",{})
        p=initial["p"]
        original=next(f for f in initial["files"] if f["name"]=="调研笔记.txt")
        app.dispatch(lib,"watchFiles",dict(p=p))
        assert lib.watch_handle
        app.dispatch(lib,"trash",dict(p=p,f=original["id"]))
        restored=app.dispatch(lib,"undo",dict(p=p))
        assert lib.path(p,original["id"]).is_file()
        assert next(f for f in restored["files"] if f["id"]==original["id"])["trash"]==0
        app.dispatch(lib,"watchFiles",dict(p=p))
        assert lib.watch_handle and lib.watch_identity[1]==lib.path(p,None).stat().st_ino
        versions=app.dispatch(lib,"backup",dict(p=p,name="监听中快照"))
        path=lib.path(p,original["id"])
        path.write_text("外部修改",encoding="utf8")
        changed=app.dispatch(lib,"watchFiles",dict(p=p))
        assert next(f for f in changed["files"] if f["id"]==original["id"])["size"]==path.stat().st_size
        app.dispatch(lib,"rollback",dict(p=p,id=versions[0]["id"]))
        assert "潮线" in path.read_text(encoding="utf8")
        app.dispatch(lib,"watchFiles",dict(p=p))
        assert lib.watch_handle and lib.watch_identity[1]==lib.path(p,None).stat().st_ino
        renamed=path.with_name("外部改名.txt")
        path.rename(renamed)
        refreshed=app.dispatch(lib,"watchFiles",dict(p=p))
        assert next(f for f in refreshed["files"] if f["id"]==original["id"])["name"]==renamed.name
    finally:
        if getattr(lib,"watch_handle",None):
            import win32file
            win32file.FindCloseChangeNotification(lib.watch_handle)
        lib.db.close()
print("PASS: undo and named rollback swap watched directories, restore content and retain external rename identity")

