"""Exercise the native core against a disposable Windows project."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library import Library, native_hide
from graph_ops import balanced_positions, directory_map, arrange_canvas

with tempfile.TemporaryDirectory() as folder:
    lib = Library(Path(folder) / "library")
    try:
        p = lib.create("目录测试")
        top = lib.folder(p, None, "📐 方案")
        middle = lib.folder(p, top, "装配")
        doc = lib.new_file(p, middle, "图纸.txt")
        source = lib.path(p, doc)
        source.write_bytes(b"v1")
        native_hide(lib.path(p, top), True)
        before = lib.state(p)
        assert all(item["hidden"] for item in before["files"])
        assert lib.state(p, lib.refresh(p)) == before
        statements = []
        lib.db.set_trace_callback(statements.append)
        hidden = lib.manifest(p, "hidden")
        lib.db.set_trace_callback(None)
        assert len(statements) == 2, statements
        assert len(hidden) == 3 and not lib.manifest(p, "visible")
        assert hidden[-1]["path"] == "📐 方案/装配/图纸.txt"
        native_hide(lib.path(p, top), False)
        with lib.db:
            lib.db.execute("update files set soft=1 where id=?", (middle,))
        assert [item["id"] for item in lib.manifest(p, "visible")] == [top]
        source.rename(source.with_name("新图.txt"))
        lib.refresh(p)
        assert lib.path(p, doc).name == "新图.txt"
        directory_map(lib, p, include_hidden=True)
        arrange_canvas(lib, p)
        assert len(lib.state(p)["nodes"]) == 3
        source = lib.path(p, doc)
        source.write_bytes(b"longer")
        updated = next(row for row in lib.state(p)["files"] if row["id"] == doc)
        assert updated["size"] == 6 and updated["modified"] == str(source.stat().st_mtime_ns)
        lib.relocate(p, middle, "trash")
        assert [item["id"] for item in lib.manifest(p, "all")] == [top]
        lib.relocate(p, middle, "restore")
        assert lib.manifest(p, "hidden")[-1]["id"] == doc
        assert balanced_positions({i: i-1 if i else None for i in range(2000)}, 5)[1999] == (559725, 0)
    finally:
        lib.db.close()

print("PASS: Rust core, Windows attributes, refresh, exports, bindings, deep layout")
