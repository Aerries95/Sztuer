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
    margin=380 if state.get("relations") else 60
    left=min(n["x"] for n in nodes.values())-margin
    top=min(n["y"] for n in nodes.values())-margin
    width=max(n["x"] for n in nodes.values())+211+margin-left
    height=max(n["y"] for n in nodes.values())+180+margin-top
    scale=min(2,12000/max(width,height),math.sqrt(24000000/(width*height)))
    canvas=Image.new("RGB",(math.ceil(width*scale),math.ceil(height*scale)),"#ffffff")
    draw=ImageDraw.Draw(canvas)
    def point(x,y):
        return (round((x-left)*scale),round((y-top)*scale))
    def font(size):
        return ImageFont.truetype(str(font_path),max(1,round(size*scale)))
    title_font,status_font=font(19),font(14)
    edges={(e["src"],e["dst"]) for e in state["edges"]}
    links=[dict(src=n["parent"],dst=n["id"],branch=True) for n in nodes.values() if n["parent"] in nodes]
    links.extend(e for e in state["edges"] if nodes[e["dst"]]["parent"]!=e["src"])
    links.extend(state.get("relations",[]))
    for e in links:
        a,b=e["src"],e["dst"]
        if a not in nodes or b not in nodes:
            continue
        start,end=nodes[a],nodes[b]
        vertical=abs(start["x"]-end["x"])<215
        axis="y" if vertical else "x"
        sign=1 if end[axis]>=start[axis] else -1
        x=start["x"]+105+(0 if vertical else sign*105)
        u=end["x"]+105-(0 if vertical else sign*105)
        y=start["y"]+((180 if a in images else 125) if sign>0 else 0) if vertical else start["y"]+65
        v=end["y"]+((180 if b in images else 125) if sign<0 else 0) if vertical else end["y"]+65
        arc=e.get("bend",0 if e.get("branch") else -48)
        cx=(x+u)/2+(arc if vertical else 0)
        cy=(y+v)/2+(0 if vertical else arc)
        color=e.get("color",start["wire_color"] if e.get("branch") else "#dc8057")
        curve=[]
        for i in range(65):
            t=i/64
            s=1-t
            if e.get("branch"):
                f=t*t*(3-2*t)
                curve.append(point(x+(u-x)*(f if vertical else t),y+(v-y)*(t if vertical else f)))
            else:
                curve.append(point(s*s*x+2*s*t*cx+t*t*u,s*s*y+2*s*t*cy+t*t*v))
        draw.line(curve,fill=color,width=max(1,round(2*scale)))
        if "label" not in e and (a,b) in edges:
            angle=math.atan2(v-cy,u-cx)
            draw.polygon([curve[-1]]+[point(u-13*math.cos(angle+k),v-13*math.sin(angle+k)) for k in (-.42,.42)],fill="#dc8057")
        if e.get("label"):
            draw.text(curve[32],e["label"],font=status_font,anchor="ms",fill=color,stroke_width=max(1,round(2*scale)),stroke_fill="white")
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
        draw.text(point(x+13,y+offset),"想法" if n["kind"]=="idea" else n["status"],font=status_font,fill="#304bd5")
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
