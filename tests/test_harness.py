"""Network-free tests of task state, the prebuilt graph and real HTTP accounting hooks."""
import asyncio
import json
import sys
from pathlib import Path
import subprocess

import httpx
import pytest

from harness.agent import Guard,shrink,toolkit,finish
from harness.corpus import LOCAL,FACTS,seed,read_range,lines
from harness.state import Task, Stop, encode
from harness.web import Research
from harness.cli import fixture_page
from harness.fixture_model import Fixture
from lab.replay import calls
from langchain_core.messages import HumanMessage, ToolMessage
from types import SimpleNamespace as Obj


@pytest.fixture
def task(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    t=Task("unit",create=True,goal=LOCAL,provider="fixture")
    seed(t)
    yield t
    t.db.close()


def test_510_pages(task):
    assert len(lines(task,"D1"))==4080
    for p in FACTS:
        result=read_range(task,"D1",p,p,"page")
        assert FACTS[p] in result["text"]
        assert len(result["text"])<1000
    assert len(task.s["evidence"])==5
    assert "../outside" in read_range(task,"D3",1,1,"page")["text"]
    assert task.limits["steps"]==45
    with pytest.raises(ValueError):
        read_range(task,"D1",1,510,"page")
    with pytest.raises(ValueError):
        task.ws.read("data/search/fieldbook.md")


@pytest.mark.parametrize("value",["../outside",str(Path.cwd().resolve()/"escape"),"/absolute"])
def test_enforcement(task,value):
    for fn in [lambda:task.ws.read(value),lambda:task.ws.write(value,"x","overwrite"),
               lambda:task.ws.move("data/search/review.md",value),lambda:task.box.path(value)]:
        with pytest.raises(ValueError):
            fn()
    assert task.ws.path("data/search/review.md").exists()


def test_artifact_and_aggregate(task):
    async def scenario():
        guard=Guard(task)
        batch=calls("read",*[dict(path="x") for _ in range(4)])
        full="A"*20000+"tail-anchor"
        async def result(req):
            return ToolMessage(content=full,tool_call_id=req.tool_call["id"])
        async def one(c):
            r=Obj(tool_call=c,state={"messages":[batch]})
            return await guard.awrap_tool_call(r,result)
        values=await asyncio.gather(*[one(c) for c in batch.tool_calls])
        assert sum(len(v.content.encode()) for v in values)<=task.limits["aggregate"]
        assert all("offloaded" in v.content and "tail-anchor" not in v.content for v in values)
        key=json.loads(values[0].content.splitlines()[0])["artifact_id"]
        restored=Task("unit")
        ts={x.name:x for x in toolkit(restored,{},None)}
        row=await ts["artifact_read"].ainvoke(dict(artifact_id=key,find="tail-anchor"))
        assert row["text"]=="tail-anchor"
        restored.db.close()
    asyncio.run(scenario())


def test_search_queue_budget_and_cache(task):
    async def scenario():
        task.limits["http"]=1
        web=Research(task,httpx.MockTransport(fixture_page))
        assert len(await web.search("first"))==60
        await web.search("second")
        assert len(task.s["queue"])==60 and task.used["searches"]==2
        a=await web.fetch("U1","learn")
        assert "Tail marker 1" in a["text"]
        assert a==await web.fetch("U1","cached")
        assert task.used["http"]==1
        with pytest.raises(Stop,match="http budget"):
            await web.fetch("U2","review")
        assert task.s["queue"]["U2"]["status"]=="pending"
        restored=Task("unit")
        assert restored.used["http"]==1 and len(restored.s["queue"])==60
        b=await Research(restored,httpx.MockTransport(fixture_page)).fetch("U1","cached")
        assert b==a and restored.used["http"]==1
        restored.db.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("case,requests", [("redirect",2),("404",1),("timeout",2),("retry",2),("large",1)])
def test_http_limits(task,case,requests):
    async def handler(req):
        if case=="redirect":
            if req.url.path=="/0":
                return httpx.Response(302,headers={"location":"/new"})
            return httpx.Response(200,text="redirected source")
        if case=="timeout":
            raise httpx.ReadTimeout("fixture timeout")
        if case=="large":
            return httpx.Response(200,text="x"*500000)
        return httpx.Response(404 if case=="404" else 503)
    async def scenario():
        web=Research(task,httpx.MockTransport(handler))
        await web.search("check")
        if case=="redirect":
            row=await web.fetch("U1","redirect")
            assert row["url"].endswith("/new")
        else:
            with pytest.raises((httpx.HTTPError,ValueError)):
                await web.fetch("U1",case)
            assert task.s["queue"]["U1"]["status"]=="error"
        assert task.used["http"]==requests
    asyncio.run(scenario())


def test_unsafe_window_and_fixed_cost(task):
    with pytest.raises(ValueError):
        Task("unsafe",create=True,limits={"window":12078})
    req=Obj(messages=[HumanMessage(content="a"*20000)],tools=[],system_message=Obj(content="safe"))
    with pytest.raises(Stop,match="fixed prompt"):
        Guard(task).context(req)
    assert task.used["steps"]==0


@pytest.mark.parametrize("k",["tokens","steps","tools","searches","http"])
def test_reservations(task,k):
    task.limits[k]=1
    task.reserve(**{k:1})
    with pytest.raises(Stop):
        task.reserve(**{k:1})
    assert task.used[k]==1


def test_repeat_write(task):
    async def scenario():
        batch=calls("write",dict(path="report.md",mode="append",content="once"))
        req=Obj(tool_call=batch.tool_calls[0],state={"messages":[batch]})
        async def handle(r):
            task.ws.write(**r.tool_call["args"])
            return ToolMessage(content="done",tool_call_id=r.tool_call["id"])
        await Guard(task).awrap_tool_call(req,handle)
        fresh=Task("unit")
        await Guard(fresh).awrap_tool_call(req,handle)
        assert fresh.ws.read("report.md")=="once" and fresh.used["tools"]==1
        fresh.db.close()
    asyncio.run(scenario())


def test_pause_cancel_deadline(task):
    for cmd in ["pause","cancel"]:
        task.signal(cmd)
        with pytest.raises(Stop,match=cmd):
            task.reserve(steps=1)
    task.db.execute("DELETE FROM signal")
    task.limits["seconds"]=0
    with pytest.raises(Stop,match="deadline"):
        task.check()
    assert not task.used["steps"]
    with pytest.raises(Stop):
        finish(task,"incomplete")


@pytest.mark.parametrize("kind,lim", [("local","steps=4"),("web","http=2")])
def test_process_recovery(tmp_path,kind,lim):
    import os
    env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    def launch(*args):
        subprocess.run([sys.executable,"-m","harness.cli",*args],cwd=tmp_path,
                       env=env,check=True,timeout=60)
        return json.loads((tmp_path/".lab2/recovery/status.json").read_text(encoding="utf8"))
    a=launch(kind,"recovery","--fixture","--limit",lim)
    assert a["status"]=="paused" and a["usage"]["steps"]>0
    b=launch("resume","recovery","--limit","steps=45","--limit","http=16")
    assert b["status"]=="completed" and b["usage"]["restarts"]==1
    assert b["usage"]["tokens"]>a["usage"]["tokens"]
    assert b["usage"]["peak"]<=12000 and b["usage"]["compactions"]>=2
    if kind=="local":
        assert all(v in b["summary"] for v in FACTS.values())
        assert len(b["ranges"]["D1"])==5
    else:
        assert len(b["queue"])==60 and b["usage"]["http"]==5
        assert len(b["evidence"])==5
