"""Audit the archived Lab 2 evidence, including interruptions, without a VPN."""
import hashlib
import json
from pathlib import Path

import pytest
from harness.recover import render

ROOT=Path(__file__).resolve().parents[1]/"evidence"
LIVE=ROOT/"lab2-live"


def data(name):
    return json.loads((LIVE/name).read_text(encoding="utf8"))


def events(name):
    return [json.loads(x) for x in (LIVE/name/"trace.jsonl").read_text(encoding="utf8").splitlines()]


@pytest.mark.parametrize("name",["base","local","web"])
def test_charges(name):
    state=data(name+"/status.json")
    usage=state["usage"]
    rows=events(name)
    assert usage["tokens"]==sum(x["charged"] for x in rows if x["event"] in ("compact","model_end"))
    assert usage["steps"]==sum(x["event"]=="model_end" for x in rows)
    assert usage["compactions"]==sum(x["event"]=="compact" for x in rows)
    assert max(x["total_reserved"] for x in rows if x["event"]=="model_start")==usage["peak"]<=12000
    assert state["status"]=="paused"
    if name=="base":
        assert state["reason"]=="baseline context limit"
    else:
        last=[e for e in rows if e["event"]=="model_end"][-1]
        assert last["finish_reason"]=="length" and not last["content"]
        assert last["usage"]["output_tokens"]==4096
        assert state["reason"]=="Incomplete report output"
        first=data("comparison.json")["harness" if name=="local" else "web"]["usage"]
        assert usage["steps"]==first["steps"]+1
        for key in ("searches","http","bytes","tools"):
            assert first[key]==usage[key]


@pytest.mark.parametrize("name",["local","web"])
def test_rendering(name):
    p=data(name+"/packet.json")
    report=(LIVE/name/"report.md").read_text(encoding="utf8")
    assert render(p)==report
    assert all("["+e["id"]+"]" in report for e in p["evidence"])


def test_local_ranges():
    state=data("local/status.json")
    packet=data("local/packet.json")
    original=ROOT/"lab2-fixture/local/workspace"
    docs={}
    for key,doc in state["files"].items():
        raw=(original/doc["current_path"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==doc["content_hash"]
        docs[key]=raw.decode().splitlines()
    for e in packet["evidence"]:
        assert docs[e["doc"]][e["line"]-1]==e["quote"]
    for row in packet["cases"]:
        a,b=row["first"],row["last"]
        assert [a,b] in state["ranges"]["D1"]
        section="\n".join(docs["D1"][a-1:b])
        assert f'first run retrieved {row["old"]} relevant' in section
        assert f'revised query retrieved {row["new"]}.' in section
    assert len(packet["cases"])==5
    assert len([x for x in packet["evidence"] if x["quote"].startswith("CONTROL ")])==5
    assert [r["usage"]["steps"] for r in events("local") if r["event"]=="start"]==[0,4]


def test_queue_and_citations():
    state=data("web/status.json")
    packet=data("web/packet.json")
    assert len(packet["queries"])==5 and len(set(packet["queries"]))==5
    assert len(packet["queue"])==12
    rows=events("web")
    reads={e["source"]:e["artifact_id"] for e in rows if e["event"]=="page_saved"}
    assert len(reads)==9
    assert len({e["url"] for e in packet["evidence"] if e["runtime"]=="Python"})==5
    for e in packet["evidence"]:
        r=state["evidence"][e["id"]]
        assert r["source"]==e["url"] and r["quote"]==e["quote"]
        assert r["content_hash"]==e["content_hash"]==state["queue"][e["uid"]]["content_hash"]
        assert reads[e["uid"]]==r["artifact_id"]
        assert r["location"]==f'lines {e["line"]}-{e["line"]}, offset {e["offset"]}'
