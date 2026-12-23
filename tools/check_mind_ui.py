"""Keyboard, link and drag checks in a disposable WebView-compatible browser."""
import sys, tempfile, threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
import app

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as pw:
    lib=app.Library(Path(tmp)/"Projects")
    server=app.make_server(lib)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(viewport={"width":1500,"height":940})
    page.set_default_timeout(4000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(server.origin+"/"+app.TOKEN+"/")
    page.locator(".node").first.click()
    key=page.keyboard.press
    key("Tab")
    entry=page.locator("#mindInput")
    entry.wait_for()
    page.keyboard.insert_text("铰链")
    key("Enter")
    page.locator(".node.idea",has_text="铰链").wait_for()
    key("Enter")
    entry.fill("滑轨")
    key("Enter")
    page.locator(".node.idea",has_text="滑轨").wait_for()
    key("Tab")
    entry.wait_for()
    key("Escape")
    assert page.locator(".node.idea").count()==2
    page.locator('[data-act="convertMind"]').click()
    page.locator(".node.idea").nth(1).wait_for(state="detached")
    key("Control+z")
    page.locator(".node.idea").nth(1).wait_for()
    key("Control+y")
    page.locator(".node.idea").nth(1).wait_for(state="detached")
    print("mind keyboard OK")
    key("Escape")
    page.locator("#mapDirection").select_option("both")
    page.wait_for_timeout(450)
    page.locator("#linkMode").select_option("relation")
    def center(locator):
        box=locator.bounding_box()
        return box["x"]+box["width"]/2,box["y"]+box["height"]/2
    def drag(start,end):
        page.mouse.move(*center(start))
        page.mouse.down()
        page.mouse.move(*center(end),steps=12)
        page.mouse.up()
    left=page.locator(".node",has_text="铰链")
    right=page.locator(".node",has_text="滑轨")
    drag(left.locator(".port.right"),right.locator(".port.left"))
    page.locator("#relLabel").fill("安装尺寸")
    page.locator("button[type=submit]").click()
    page.locator("#board .wire text",has_text="安装尺寸").wait_for()
    page.screenshot(path="mind-review.png")
    drag(left,right)
    page.get_by_text("分支已移动",exact=True).wait_for()
    p=lib.projects()[0]["id"]
    nodes={r["title"]:r for r in lib.state(p)["nodes"]}
    assert nodes["铰链"]["parent"]==nodes["滑轨"]["id"]
    assert len(lib.state(p)["relations"])==1
    print("mind drag + annotation OK")
    assert not errors,errors
    browser.close()
    server.shutdown()
    lib.db.close()
