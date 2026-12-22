"""Generate the local, editable example project's coastal print studies."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import math
import random
import tarfile
import sys

out = Path(__file__).resolve().parents[1]/"ui"
out.mkdir(exist_ok=True)
rng = random.Random(12)
w,h = 1000,530
font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf",45)
for k,name in enumerate(["海岸主视觉","潮汐色谱","海岸构成"]):
    im = Image.new("RGB",(w,h),["#f0d6ad","#dce8db","#e2d4bf"][k])
    d = ImageDraw.Draw(im)
    d.ellipse((650,-65,955,240),fill=["#e26c48","#e9b556","#d88255"][k])
    for j,color in enumerate(["#abc3b2","#88ab9e","#618e85","#376e68","#215551","#183f3e"]):
        pts = [(x, round(160+j*38+math.sin(x/245+j*.85+k)*72+math.sin(x/111+j*.7)*22)) for x in range(-3,w+4,3)]
        d.polygon(pts+[(w,h),(0,h)],fill=color)
        for a in range(4):
            d.line([(x,y+6+a*6) for x,y in pts],fill=["#c8ceae","#98b8a6","#80a697","#60968a","#538277","#376961"][j],width=2)
    if k==1:
        for i,col in enumerate(["#203f3b","#4f8076","#a7bfa9","#ead6b2","#dba753"]):
            d.rectangle((55+i*130,345,166+i*130,465),fill=col)
    im.save(out/(name+".png"),optimize=True)

im = Image.new("RGB",(256,256),"#226551")
d = ImageDraw.Draw(im)
for j in range(4):
    d.line([(35,151+j*16),(103,67+j*16),(145,115+j*16),(173,86+j*16),(222,151+j*16)],fill="#e2f0cb",width=8,joint="curve")
im.save(out/"atlas.ico",sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
im.save(out/"atlas.png")

# Cartographic contour lines represent successive elevations of a shared terrain.
w,h=1500,950
im=Image.new("RGBA",(w,h))
d=ImageDraw.Draw(im)
def elev(x,y):
    return (math.sin(x/185+y/163)+.75*math.cos(y/139-x/259)+.28*math.sin(x/82+y/91)+.12*math.cos(y/43-x/114))
step=8
grid=[[elev(x,y) for x in range(0,w+step,step)] for y in range(0,h+step,step)]
for y,row in enumerate(grid[:-1]):
    for x,a in enumerate(row[:-1]):
        vals=[a,row[x+1],grid[y+1][x+1],grid[y+1][x]]
        points=[(x*step,y*step),((x+1)*step,y*step),((x+1)*step,(y+1)*step),(x*step,(y+1)*step)]
        for level in range(math.ceil(min(vals)*9),int(math.floor(max(vals)*9))+1):
            pts=[]
            for i in range(4):
                j=(i+1)%4
                if (vals[i]<level/9)!=(vals[j]<level/9):
                    t=(level/9-vals[i])/(vals[j]-vals[i])
                    pts.append(tuple(points[i][a]+t*(points[j][a]-points[i][a]) for a in (0,1)))
            if len(pts)>=2:
                d.line(pts[:2],fill=(74,112,92,59 if level%5==0 else 34))
im.save(out/"terrain.png",optimize=True)

icons="layers panels-top-left folder-tree panel-left-close panel-left-open search folder-plus file-plus-2 folder-open folder file-text image code file archive network trash-2 download plus chevron-down chevron-right chevrons-up-down x eye eye-off hard-drive link-2 check circle circle-check circle-dot clock-3 pause pencil settings-2 move-up-right arrow-up-right hand mouse-pointer-2 minus maximize scan full-screen focus map pin compass waypoints workflow git-branch list-tree list layout-grid sun moon undo-2 rotate-ccw more-horizontal upload files palette mountain flag scan-eye bookmark package file-check icons crosshair sticky-note".split()
with tarfile.open(sys.argv[1]) as archive:
    mapping={m.name:m for m in archive.getmembers()}
    import xml.etree.ElementTree as ET
    source=[]
    for icon in icons:
        path="package/icons/"+icon+".svg"
        if path in mapping:
            svg=ET.fromstring(archive.extractfile(mapping[path]).read())
            for child in svg.iter():
                child.tag=child.tag.split("}")[-1]
            source.append("'%s':%s"%(icon,repr("".join(ET.tostring(c,encoding="unicode") for c in svg))))
    (out/"icons.js").write_text("const glyphs={"+",\n".join(source)+"};",encoding="utf8")
    for license in ("package/LICENSE","package/LICENSE.md"):
        if license in mapping:
            (out/"Lucide-LICENSE.txt").write_bytes(archive.extractfile(mapping[license]).read())
            break

