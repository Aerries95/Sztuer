"""Render a complete project graph independently of the visible viewport."""
import math
import os
import tempfile
import time
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps


def render_graph(lib,p,font_path,show_hidden=False,state=None):
    state=state if state is not None else lib.state(p)
    nodes={n["id"]:n for n in state["nodes"]}
    files={f["id"]:f for f in state["files"] if not f["inTrash"] and (show_hidden or not f["hidden"])}
    images={}
    for b in state["binds"]:
        f=files.get(b["f"])
        if f and Path(f["name"]).suffix.lower() in (".png",".jpg",".jpeg",".webp",".gif",".bmp"):
            images.setdefault(b["n"],f)
    left=min(n["x"] for n in nodes.values())-40
    top=min(n["y"] for n in nodes.values())-40
    width=max(n["x"] for n in nodes.values())+251-left
    height=max(n["y"] for n in nodes.values())+220-top
    scale=min(2,12000/max(width,height),math.sqrt(24000000/(width*height)))
    canvas=Image.new("RGB",(math.ceil(width*scale),math.ceil(height*scale)),"#ffffff")
    draw=ImageDraw.Draw(canvas)
    def point(x,y):
        return (round((x-left)*scale),round((y-top)*scale))
    def font(size):
        return ImageFont.truetype(str(font_path),max(1,round(size*scale)))
    title_font,status_font=font(19),font(14)
    links=[(n["parent"],n["id"]) for n in nodes.values() if n["parent"] in nodes]
    links.extend((e["src"],e["dst"]) for e in state["edges"])
    spanning={a for a,b in links if nodes[b]["x"]-nodes[a]["x"]>422}
    for a,b in links:
        start,end=nodes[a],nodes[b]
        x,y=start["x"]+211,start["y"]+65
        ex,ey=end["x"],end["y"]+65
        # Keep backwards links within the image bounds.
        bend=min(32,abs(ex-x)/2) if ex<x else max(20,(ex-x)*.52)
        obstacles=sorted((n["y"] for n in nodes.values() if x<=n["x"]<=ex-211)) if ex-x>211 else []
        if obstacles:
            lane=y
            bottom=-math.inf
            for obstacle in obstacles:
                if obstacle-6>bottom:
                    lane_top=obstacle-6
                bottom=max(bottom,obstacle+186)
                if lane_top<=y<=bottom:
                    lane=lane_top if y-lane_top<bottom-y else bottom
            curve=[point(px,py) for px,py in ((x,y),(x+24,y),(x+24,lane),
                   (ex-24,lane),(ex-24,ey),(ex,ey))]
        elif a in spanning and ex-x>=48:
            curve=[point(px,py) for px,py in ((x,y),(x+24,y),(x+24,ey),(ex,ey))]
        else:
            curve=[]
            for i in range(49):
                t=i/48;s=1-t
                curve.append(point(s**3*x+3*s*s*t*(x+bend)+3*s*t*t*(ex-bend)+t**3*ex,
                                   (s**3+3*s*s*t)*y+(3*s*t*t+t**3)*ey))
        draw.line(curve,fill=start["wire_color"],width=max(1,round(2*scale)))
    for n in nodes.values():
        x,y=n["x"],n["y"]
        picture=images.get(n["id"])
        draw.rounded_rectangle([point(x,y),point(x+211,y+(180 if picture else 125))],
                               radius=round(8*scale),fill="#fffefa",outline="#383758",width=max(1,round(scale)))
        if picture:
            try:
                with Image.open(lib.path(p,picture["id"])) as im:
                    thumb=ImageOps.exif_transpose(im).convert("RGBA")
                    thumb.thumbnail((max(1,round(195*scale)),max(1,round(88*scale))))
                    px,py=point(x+105,y+50)
                    canvas.paste(thumb,(px-thumb.width//2,py-thumb.height//2),thumb)
            except OSError:
                pass
        offset=96 if picture else 22
        draw.text(point(x+13,y+offset),n["status"],font=status_font,fill="#304bd5")
        title=n["title"]
        while title and draw.textlength(title+("…" if title!=n["title"] else ""),font=title_font)>185*scale:
            title=title[:-1]
        draw.text(point(x+13,y+offset+26),title+("…" if title!=n["title"] else ""),font=title_font,fill="#29293b")
    return canvas


def clipboard_formats(canvas):
    with BytesIO() as png, BytesIO() as bmp:
        canvas.save(png,format="PNG")
        canvas.save(bmp,format="BMP")
        # CF_DIB starts at the bitmap information header, after the 14-byte file header.
        return png.getvalue(),bmp.getvalue()[14:]


def put_clipboard_image(owner,png,dib):
    import win32clipboard as clipboard
    png_format=clipboard.RegisterClipboardFormat("PNG")
    for attempt in range(6):
        try:
            clipboard.OpenClipboard(owner)
            break
        except clipboard.error:
            if attempt==5:
                raise ValueError("剪贴板正被占用，请稍后再试。") from None
            time.sleep(.03)
    try:
        clipboard.EmptyClipboard()
        clipboard.SetClipboardData(png_format,png)
        clipboard.SetClipboardData(clipboard.CF_DIB,dib)
    finally:
        clipboard.CloseClipboard()


def save_graph(lib,p,dest,font_path,show_hidden=False):
    with render_graph(lib,p,font_path,show_hidden) as canvas, tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as out:
        temp=Path(out.name)
        try:
            canvas.save(out,format="PNG")
            out.close()
            os.replace(temp,dest)
        finally:
            out.close()
            temp.unlink(missing_ok=True)
