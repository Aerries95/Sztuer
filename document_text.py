"""Extract text only from documents explicitly attached to the current request."""
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from pypdf import PdfReader


def legacy_word(path):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    word=None
    try:
        word=win32com.client.DispatchEx("Word.Application")
        word.Visible=False
        word.DisplayAlerts=0
        word.AutomationSecurity=3
        doc=word.Documents.Open(str(path),ConfirmConversions=False,ReadOnly=True,AddToRecentFiles=False,Visible=False,
                                PasswordDocument="Sztuer-readonly",WritePasswordDocument="Sztuer-readonly")
        try:
            return doc.Content.Text
        finally:
            doc.Close(False)
    except Exception as e:
        raise ValueError("旧版 .doc 需要本机 Microsoft Word；也可另存为 .docx 后读取。") from e
    finally:
        if word:
            word.Quit(False)
        pythoncom.CoUninitialize()


def extract(path,limit=24000):
    kind=path.suffix.lower()
    if path.stat().st_size>64*1024*1024:
        raise ValueError("单份附件上限为 64 MB。")
    if kind==".pdf":
        reader=PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("请先解锁加密 PDF。")
        chunks=[]
        length=0
        for number,page in enumerate(reader.pages,1):
            content=(page.extract_text() or "").strip()
            if content:
                chunks.append(f"第 {number} 页\n{content}")
                length+=len(content)
            if limit and length>limit:
                break
        body="\n".join(chunks)
    elif kind==".docx":
        with ZipFile(path) as archive:
            if archive.getinfo("word/document.xml").file_size>32*1024*1024:
                raise ValueError("Word 文档正文过大。")
            root=ET.fromstring(archive.read("word/document.xml"))
        ns="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        body="\n".join("".join(t.text or "" for t in para.iter(ns+"t")) for para in root.iter(ns+"p"))
    elif kind==".doc":
        body=legacy_word(path)
    else:
        raise ValueError("支持 .docx、.doc 和 .pdf。")
    if not body.strip():
        raise ValueError("未找到可读取的正文，扫描文档请先进行 OCR。")
    return body[:limit]+"\n[正文已截断]" if limit and len(body)>limit else body


def search_directory(lib,p,files,scope,prompt,excluded):
    import re
    import heapq
    from collections import defaultdict
    from pypdf.errors import PdfReadError
    from zipfile import BadZipFile
    folders={f["id"] for f in files if f["dir"]}
    if scope!="root" and scope not in folders:
        raise ValueError("检索目录已移除或隐藏。")
    children=defaultdict(list)
    for f in files:
        children[f["parent"]].append(f)
    words=set(re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]{1,}",prompt.casefold()))
    terms=set(words)
    for word in words:
        if re.fullmatch(r"[\u3400-\u9fff]+",word):
            terms.update(word[i:i+2] for i in range(len(word)-1))
    best=[]
    folders=[None if scope=="root" else scope]
    while folders:
        for f in children[folders.pop()]:
            if f["dir"]:
                folders.append(f["id"])
                continue
            ext=Path(f["name"]).suffix.lower()
            if f["id"] in excluded or ext not in (".pdf",".doc",".docx",".md",".txt"):
                continue
            path=lib.path(p,f["id"])
            try:
                info=path.stat()
                if info.st_size>64*1024*1024:
                    continue
                if ext in (".txt",".md"):
                    raw=path.read_bytes()
                    try: body=raw.decode("utf-8-sig")
                    except UnicodeDecodeError: body=raw.decode("gb18030")
                else:
                    body=extract(path,None)
                if path.stat().st_mtime_ns!=info.st_mtime_ns:
                    continue
            except (ValueError,OSError,KeyError,PdfReadError,BadZipFile,ET.ParseError):
                continue
            pages=re.split(r"(?m)^第 (\d+) 页\n",body) if ext==".pdf" else [body]
            blocks=zip(pages[1::2],pages[2::2]) if len(pages)>1 else [(None,body)]
            for page,block in blocks:
                for start in range(0,len(block),1100):
                    excerpt=block[start:start+1400]
                    lower=excerpt.casefold()
                    score=sum(min(4,lower.count(t))+3*(t in f["name"].casefold()) for t in terms)
                    if score:
                        entry=(score,f["id"],int(page or 0),start,excerpt,str(info.st_mtime_ns),f["name"])
                        heapq.heappush(best,entry)
                        if len(best)>12:heapq.heappop(best)
    docs={}
    for _,fid,page,start,text,version,name in sorted(best,reverse=True):
        doc=docs.setdefault(fid,dict(id=fid,name=name,version=version,text=""))
        doc["text"]+=("\n第 "+str(page)+" 页\n" if page else "\n")+text+"\n"
    return list(docs.values())


def read_attachments(lib,p,files,ids):
    if not isinstance(ids,(list,tuple)) or len(ids)>4:
        raise ValueError("每次最多附加四份文档。")
    choices={f["id"]:f for f in files if not f["dir"]}
    result=[]
    for fid in ids:
        if fid in choices:
            path=lib.path(p,fid)
        else:
            path=getattr(lib,"picked_docs",{}).get((p,fid))
            if not path:
                raise ValueError("附件已失效，请重新选择。")
        stamp=path.stat().st_mtime_ns
        text=extract(path)
        if path.stat().st_mtime_ns!=stamp:
            raise ValueError("读取期间附件已变化，请重试。")
        result.append({"id":fid,"name":path.name,"version":str(stamp),"text":text})
    return result
