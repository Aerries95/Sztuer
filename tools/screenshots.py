"""Capture the README from a temporary ledger with invented receipts."""
from pathlib import Path
import sys
import tempfile
import threading
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app
import flow_agent

output = ROOT / "docs" / "images"
output.mkdir(parents=True, exist_ok=True)

def receipt(path,title,items,accent):
    image=Image.new("RGB",(790,510),"#fffdf8")
    draw=ImageDraw.Draw(image)
    def write(x,y,txt,size,color="#282a47",anchor="la"):
        draw.text((x,y),txt,font=ImageFont.truetype(str(ROOT/"ui"/"Xiaolai.ttf"),size),fill=color,anchor=anchor)
    draw.rectangle((0,0,790,15),fill=accent)
    write(44,40,title,43)
    write(735,52,"示例收据",26,anchor="ra")
    draw.line((42,112,748,112),fill="#393a55",width=2)
    for i,(item,amount) in enumerate(items):
        write(46,145+i*59,item,31)
        write(738,145+i*59,"¥ %.2f"%amount,31,anchor="ra")
    draw.rounded_rectangle((42,342,748,423),12,fill=accent)
    write(60,361,"合计",35)
    write(730,361,"¥ %.2f"%sum(v for _,v in items),35,anchor="ra")
    write(46,451,"五月工作室  /  演示数据",22)
    image.save(path)

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as pw:
    folder=Path(tmp)
    lib=app.Library(folder/"library")
    p=lib.create("五月工作室 · 月度记账")
    app.dispatch(lib,"init",{})
    inbox=lib.folder(p,None,"01  原始票据")
    bank=lib.folder(p,None,"02  流水与对账")
    reports=lib.folder(p,None,"03  月度归档")
    receipt(folder/"印刷费收据.png","海报与样册印刷",[("海报打样",64),("手册印刷",192),("装订",32)],"#ffd887")
    receipt(folder/"文具收据.png","办公文具",[("手账本",32),("记号笔",24),("便签纸",12)],"#b6eacb")
    (folder/"五月流水.csv").write_text("日期,摘要,支出\n05-09,办公文具,68\n05-15,印刷费,288\n",encoding="utf8")
    (folder/"核对记录.md").write_text("# 五月对账\n\n文具 68 元，印刷 288 元。两笔支出合计 356 元。",encoding="utf8")
    (folder/"月结清单.md").write_text("归档票据原件、流水和复核意见。",encoding="utf8")
    files=[]
    for parent,name in [(inbox,"印刷费收据.png"),(inbox,"文具收据.png"),(bank,"五月流水.csv"),(bank,"核对记录.md"),(reports,"月结清单.md")]:
        files.extend(lib.import_paths(p,parent,[folder/name]))
    ids=[]
    for title,status,parent,x,y,bound,note in [
        ("五月记账","进行中",None,0,135,[bank],"将本月收据与银行流水逐笔核对。"),
        ("印刷支出","完成",0,290,0,[files[0]],"海报、样册与装订共 288 元。"),
        ("办公采购","完成",0,290,256,[files[1]],"文具收据共 68 元。"),
        ("核对流水","审核",1,580,0,[files[2],files[3]],"两笔支出合计 356 元，等待复核。"),
        ("月结归档","待开始",2,580,256,[files[4]],"核对完成后，导出本月票据与清单。")]:
        n=lib.edit_node(p,dict(title=title,status=status,parent=ids[parent] if parent is not None else None,x=x,y=y,note=note))
        ids.append(n)
        for f in bound:
            lib.bind(p,n,f)
    flow_agent.execute(lib,p,dict(action="create",name="月末对账",steps=[{"title":"收集票据"},{"title":"核对流水"},{"title":"金额一致？","kind":"diamond"},{"title":"复核记录"},{"title":"整理凭证"},{"title":"月结归档"}],links=[[0,1],[1,2],[2,3],[3,4],[4,5],[2,0]]))
    server=app.make_server(lib)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(viewport={"width":1472,"height":884},device_scale_factor=1.25)
    page.set_default_timeout(7500)
    page.goto(server.origin+"/"+app.TOKEN+"/")
    page.locator(".node").first.wait_for()
    page.evaluate("document.fonts.ready")
    def capture(name):
        page.mouse.move(1260,47)
        page.wait_for_timeout(500)
        page.screenshot(path=output/(name+".png"))
    capture("ledger")
    page.locator(".tree-row",has_text="印刷费收据.png").click()
    page.locator(".previewimg").wait_for()
    capture("receipt")
    page.locator('[data-act="dismiss"]').first.click()
    page.locator("#flowSwitch").click()
    page.locator("#flowSave",has_text="已保存").wait_for()
    page.locator("#flowFit").click()
    capture("reconcile")
    page.locator("#mapSwitch").click()
    page.locator('[data-act="theme"]').click()
    page.locator(".node",has_text="核对流水").first.click()
    capture("review")
    browser.close()
    server.shutdown()
    lib.db.close()
