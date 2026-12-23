"""Verify native startup resources in the actual one-file executable."""
from pathlib import Path
import sys
from xml.etree import ElementTree
from PyInstaller.archive.readers import CArchiveReader

archive = CArchiveReader(sys.argv[1])
files = {entry.replace(chr(92), "/"): entry for entry in archive.toc}
for asset in (
    "native/bin/sztuer_core.dll", "native/bin/AtlasWindow.exe", "native/bin/AtlasWindow.xaml",
    "native/bin/Microsoft.Web.WebView2.Core.dll",
    "native/bin/Microsoft.Web.WebView2.Wpf.dll", "native/bin/WebView2Loader.dll",
    "ui/Xiaolai.ttf", "ui/hand.css", "ui/editor/ink.js", "ui/Sketchpop-Bold.woff2",
    "ui/KevinSans-Regular.woff2", "ui/KevinSans-Bold.woff2", "ui/sztuer.ico",
    "ui/mind.js", "ui/mind.css", "ui/index.html", "ui/editor/main.js", "ui/editor/main.css", "ui/flow.js",
):
    if asset not in files or not archive.extract(files[asset]):
        raise SystemExit(f"Missing resource: {asset}")
core = archive.extract(files["native/bin/sztuer_core.dll"])
if core != (Path(__file__).resolve().parents[1] / "native/bin/sztuer_core.dll").read_bytes():
    raise SystemExit("Packaged Rust core is stale")
layout = archive.extract(files["native/bin/AtlasWindow.xaml"])
ElementTree.fromstring(layout)
if layout != (Path(__file__).resolve().parents[1] / "native/AtlasWindow.xaml").read_bytes():
    raise SystemExit("Packaged window layout is stale")
print("PASS: native layout, WebView2 runtime and editor resources")
