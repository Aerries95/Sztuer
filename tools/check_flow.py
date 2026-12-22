import sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
from library import Library

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
    lib=Library(Path(root)/"lib")
    state=app.dispatch(lib,"init",{})
    p=state["p"]
    def run(action,**a):
        return app.dispatch(lib,"flow",dict(p=p,action=action,**a))
    board=run("open")
    assert board["elements"]==[]
    key=board["id"]
    clone=run("copy",id=key)
    assert clone["id"]!=key
    e=dict(id="shape",type="rectangle",x=0,y=0,width=200,height=90)
    saved=run("save",id=key,rev=board["rev"],elements=[e],view={})
    assert run("open",id=clone["id"])["elements"]==[]
    try:
        app.dispatch(lib,"flow",dict(p=lib.create("其他"),action="open",id=key))
        raise AssertionError()
    except ValueError:
        pass
    snap=lib.history.capture(p)
    converted=run("convert",id=key,rev=saved["rev"],shape="shape",title="公差",parent=None)
    assert lib.node(p,converted["node"])["title"]=="公差"
    app.dispatch(lib,"undo",dict(p=p))
    assert run("open",id=key)["elements"]==[e]
    assert len(lib.state(p)["nodes"])==len(state["nodes"])
    run("delete",id=key)
    lib.history.restore(p,snap)
    assert run("open",id=key)["elements"]==[e]
    conflict=run("save",id=key,rev=saved["rev"],elements=[],view={})
    assert conflict["conflict"] and conflict["id"]!=key
    assert run("open",id=key)["elements"]==[e]
    bridge=app.Bridge(lib)
    lib.db.execute("insert into chatgpt_links(p,token) values(?,?)",(p,"temporary"))
    def available():
        return [t["name"] for t in bridge.rpc(p,{"method":"tools/list"})["result"]["tools"]]
    assert "flowchart" not in available()
    bridge.allow_flow(p,True)
    assert "flowchart" in available()
    spec={"name":"装配检查","steps":[{"title":"建模"},{"title":"干涉？","kind":"diamond"}],"links":[[0,1],[1,0]]}
    response=bridge.rpc(p,{"method":"tools/call","params":{"name":"flowchart","arguments":{"action":"create",**spec}}})
    assert not response["result"].get("isError")
    generated=run("open",id=run("list")[-1]["id"])
    assert len(generated["elements"])==6
    assert len(lib.state(p)["nodes"])==len(state["nodes"])
    import assistant_ops
    proposal=assistant_ops.validate(assistant_ops.context(lib,p),{"reply":"生成","actions":[{"type":"flow",**spec}]})
    assistant_ops.apply(lib,p,proposal)
    assert len(run("list"))==5
    from graph_ops import make_node,connect
    first=make_node(lib,p,"前置",0,0)
    second=make_node(lib,p,"后置",200,0)
    connect(lib,p,first,second,flow=True)
    assert not lib.node(p,second)["parent"]
    try:
        connect(lib,p,second,first,flow=True)
        raise AssertionError("cycle")
    except ValueError:
        pass
    lib.db.close()
    print("flow OK")
