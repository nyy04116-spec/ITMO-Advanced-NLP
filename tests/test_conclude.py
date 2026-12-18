import asyncio
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from lab.replay import Script
from harness.state import Task, Stop, sha
from harness.corpus import seed, read_range, FACTS, LOCAL
from harness.conclude import prepare, conclude


def local(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    t=Task("finish-local",create=True,goal=LOCAL)
    t.s.update(model="fixture",status="paused")
    seed(t)
    for page in FACTS:
        read_range(t,"D1",page,page,"page")
    for doc in ("D2","D3"):
        read_range(t,doc,1,1,"page")
    t.save()
    return t


def test_finish_idempotent(monkeypatch,tmp_path):
    t=local(monkeypatch,tmp_path)
    fixture=Script(responses=[AIMessage(content="Fixture citations [E1] [E2] [E3] [E4] [E5] [E6] [E7].")])
    for _ in range(2):
        asyncio.run(conclude(t,fixture))
        assert t.s["status"]=="completed"
        assert t.used["steps"]==1
        assert t.used["http"]==0 and t.used["searches"]==0
        assert t.used["peak"]<=t.limits["window"]
        assert t.limits["output"]==1152
    t.db.close()


def test_changed_local_doc(monkeypatch,tmp_path):
    t=local(monkeypatch,tmp_path)
    t.ws.path("data/search/review.md").write_text("changed",encoding="utf8")
    with pytest.raises(ValueError,match="Source changed"):
        prepare(t)
    t.db.close()


def test_cached_sources(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    t=Task("finish-web",kind="web",create=True)
    t.s["queries"]=[dict(status="done",query=x) for x in ["one","two"]]
    for i in range(5):
        body=f"Project {i} uses PostgreSQL for persistent workflow state."
        t.s["queue"][f"U{i}"]=dict(status="done",body=t.artifact(body),title=f"Item {i}",
            final_url=f"https://fixture.invalid/{i}",content_hash=sha(body))
    t.limits.update(searches=0,http=0)
    for _ in range(2):
        assert "[E5]" in prepare(t)
        assert len(t.s["evidence"])==5
        assert t.used["http"]==t.used["searches"]==0
    t.s["queue"]["U2"]["body"]=t.artifact("changed")
    with pytest.raises(Stop):
        prepare(t)
    t.db.close()
