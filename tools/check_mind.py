"""Exercise migration and editing against disposable project databases."""
import sqlite3
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
from library import Library


def legacy(path, cycle=False):
    path.mkdir()
    db = sqlite3.connect(path / 'atlas.sqlite')
    db.executescript("""
        create table nodes(id text primary key,p text,parent text,title text,status text,x real,y real,note text);
        create table projects(id text primary key,name text);
        insert into projects values('p','示例');
        insert into nodes values('a','p',null,'甲','待开始',0,0,'');
        insert into nodes values('b','p','a','乙','完成',280,0,'');
    """)
    if cycle:
        db.execute("update nodes set parent='b' where id='a'")
    db.commit()
    db.close()


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    path = Path(temp) / 'library'
    legacy(path)
    for i in range(2):
        lib = Library(path)
        s = lib.state('p')
        assert len(s["edges"]) == 1
        assert s["progress"]["total"] == s["progress"]["done"] == 1
        lib.db.close()
    broken = Path(temp) / 'broken'
    legacy(broken, True)
    try:
        Library(broken)
        raise AssertionError("cycle accepted")
    except ValueError:
        db = sqlite3.connect(broken / "atlas.sqlite")
        assert "kind" not in [c[1] for c in db.execute("pragma table_info(nodes)")]
        db.close()
    print("legacy migration OK")

    lib = Library(path)
    def run(action, **kw):
        return app.dispatch(lib, "mind", dict(p="p", action=action, **kw))
    def check_failure(action, **kw):
        before = lib.history.graph("p")
        try:
            run(action, **kw)
            raise AssertionError("accepted " + action)
        except ValueError:
            assert before == lib.history.graph("p")
    added = run("add", parent="b", title="铰链")
    c = added["selected"]
    assert added["progress"] == s["progress"]
    assert lib.node("p", c)["kind"] == "idea"
    run("relation", src="a", dst=c, label="尺寸")
    run("relation", src=c, dst="a", label="反向")
    check_failure("dependency", src=c, dst="a")
    check_failure("parent", n="a", parent=c)
    run("convert", n=c, kind="task")
    run("dependency", src="b", dst=c)
    check_failure("dependency", src=c, dst="a")
    check_failure("convert", n=c, kind="idea")
    run("convert", n=c, kind="idea", confirm=True)
    assert len(lib.state("p")["edges"]) == 1
    assert len(app.dispatch(lib,"undo",dict(p="p"))["edges"]) == 2
    assert len(app.dispatch(lib,"redo",dict(p="p"))["edges"]) == 1
    run("parent", n=c, parent="a")
    run("layout", direction="both")
    assert lib.node("p", "b")["x"] * lib.node("p", c)["x"] < 0
    run("layout", direction="down")
    assert lib.node("p", "b")["y"] > lib.node("p", "a")["y"]
    run("move", positions=[dict(id=c,x=33,y=987)])
    run("add", parent="a",title="滑轨")
    assert lib.node("p",c)["y"]==987
    duplicate=run("copy",n="a")
    assert len(duplicate["nodes"])==8 and len(duplicate["relations"])==4
    endpoints = {e[key] for e in duplicate["edges"] for key in ("src","dst")}
    assert not any(n["kind"]=="idea" and n["id"] in endpoints for n in duplicate["nodes"])
    lib.db.close()
    lib=Library(path)
    assert lib.state("p")["layouts"][0]["direction"]=="down"
    lib.db.close()
    print("types, branch copy, relations, cycles, undo, redo, layouts OK")
