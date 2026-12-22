import sys,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
import app
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root, sync_playwright() as pw:
    lib=app.Library(Path(root)/"projects")
    server=app.make_server(lib)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(viewport={"width":1440,"height":900})
    page.set_default_timeout(15000)
    failures=[]
    page.on("pageerror",lambda e:(failures.append(str(e)[:200]),print(e)))
    page.on("request",lambda r:failures.append(r.url[:80]) if r.url.startswith("http") and not r.url.startswith(server.origin) else None)
    clipboard=[]
    def dialog(kind,**kw):
        if kind=="clipboardImage":
            clipboard.append(kw["png"])
            return True
        return str(Path(root)/"export.png")
    app.dialog=dialog
    errors=set()
    page.on("console",lambda m:(errors.add(m.text[:36]),print(m.text[:155]) if len(errors)<5 and "font" not in m.text else None) if m.type=="error" else None)
    page.on("response",lambda r:print(r.status,r.url.split("/")[-1]) if r.status>=400 else None)
    page.on("dialog",lambda d:d.dismiss())
    page.goto(server.origin+"/"+app.TOKEN+"/")
    page.locator("#flowSwitch").click()
    page.locator("#flowSave",has_text="已保存").wait_for()
    page.locator(".flowList button").first.click()
    page.locator("#inspector h2").wait_for()
    page.locator("#mapSwitch").click()
    page.locator("#flowSwitch").click()
    page.locator("#flowSave",has_text="已保存").wait_for()
    assert page.evaluate("window.flowHost.board.elements.length")>0
    page.frame_locator("#flowFrame").locator("canvas").first.wait_for()
    page.locator("#flowImage").click()
    page.get_by_text("流程图已导出",exact=True).wait_for()
    assert (Path(root)/"export.png").read_bytes().startswith(bytes.fromhex("89504e47"))
    page.locator("#flowCopy").click()
    page.get_by_text("流程图已复制",exact=True).wait_for()
    assert clipboard[0].startswith(bytes.fromhex("89504e47"))
    page.mouse.click(630,300)
    page.keyboard.press("r")
    page.mouse.move(580,265)
    page.mouse.down()
    page.mouse.move(782,359,steps=12)
    page.mouse.up()
    page.mouse.click(690,305,button="right")
    page.locator("#flowPopup").get_by_text("转为项目节点").click()
    page.locator("#flowTitle").fill("公差复核")
    page.locator("#modal button[type=submit]").click()
    page.get_by_text("已加入思维导图",exact=True).wait_for()
    page.locator("#inspector h2",has_text="公差复核").wait_for()
    page.locator("#mapSwitch").click()
    page.locator(".node",has_text="公差复核").first.wait_for()
    import flow_agent
    p=lib.projects()[0]["id"]
    with lib.lock:
        flow_agent.execute(lib,p,dict(action="create",name="装配流程",steps=[{"title":"零件建模"},{"title":"装配检查"},{"title":"是否干涉","kind":"diamond"},{"title":"调整公差"},{"title":"重新装配"},{"title":"测试通过"}],links=[[0,1],[1,2],[2,3],[3,4],[4,5],[2,0]]))
    page.locator("#flowSwitch").click()
    page.locator("#flowSave",has_text="已保存").wait_for()
    page.locator("#sheets").click()
    page.locator("#flowPopup").get_by_text("装配流程").click()
    page.locator("#sheets",has_text="装配流程").wait_for()
    page.locator("#flowSave",has_text="已保存").wait_for()
    page.locator("#penStyle").click()
    page.get_by_role("button",name="应用手绘").click()
    page.locator("#modal").wait_for(state="hidden")
    page.locator("#flowFit").click()
    page.locator("#toast").wait_for(state="hidden")
    page.screenshot(path="editor-review.png")
    assert not failures,failures
    print("editor OK",list(errors)[:3])
    browser.close()
    server.shutdown()
    lib.db.close()
