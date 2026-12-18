"""Network-free checks of Lab 4 state, source references and recorded Temporal runs."""
import asyncio
import hashlib
import json
from pathlib import Path
import pytest
from automation.archive import audit
from automation.store import corpus,unit,level0,open_report,publish,queue
from automation.control import scan,schedule
from temporalio.client import ScheduleOverlapPolicy

ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture(params=["lab4-fixture","lab4-live"])
def archive(request):
    return ROOT/"evidence"/request.param


def lines(archive,file):
    return [json.loads(l) for l in (archive/file).read_text(encoding="utf8").splitlines()]


def test_recorded_workflows(archive):
    index=json.loads((archive/"L0.json").read_text(encoding="utf8"))
    traces=lines(archive,"automation.jsonl")
    files={f.relative_to(archive).as_posix():f.read_bytes() for f in (archive/"data").rglob("*.md")}
    assert audit(index,traces,files)["scheduled_periods"]==2
    history=lines(archive,"history.jsonl")
    expected="qwen3.8-27b" if archive.name=="lab4-live" else "fixture"
    assert {e["provider"] for e in traces if e["event"]=="worker_start"}=={expected}
    assert {e["run_id"] for e in traces if e["event"]=="activity_error"}=={
        e["run_id"] for e in traces if e["event"]=="injected_failure"}
    done={r["run_id"] for r in history if r["event"]=="WORKFLOW_EXECUTION_COMPLETED"}
    assert len(done)==7
    assert done=={r["run_id"] for r in traces if r["event"]=="activity_finish"}
    activities={(r["run_id"],r["event_id"]):r["activity"] for r in history if "activity" in r}
    assert {activities[r["run_id"],r["scheduled_id"]] for r in history if r.get("attempt")==2}=={
        "analyze_scope","index_arrival","publish_report"}
    assert all(r["max_attempts"]==3 for r in history if "activity" in r)
    assert all(max(r.get("input_bytes",0),r.get("result_bytes",0))<2048 for r in history)
    assert not any(r.get("attempt",0)>3 for r in history)
    assert len([r for r in traces if r["event"]=="injected_failure"])==1


def test_reports_preserve_evidence(archive):
    index=json.loads((archive/"L0.json").read_text(encoding="utf8"))
    states=json.loads((archive/"checks.json").read_text(encoding="utf8"))["tasks"]
    nav=json.loads((archive/"navigation.json").read_text(encoding="utf8"))
    assert index["counts"]==dict(documents=4,fragments=12)
    assert len(nav)==4
    for item in index["reports"]:
        body=(archive/item["path"]).read_text(encoding="utf8")
        record=states[item["task_id"]]
        assert len(record["notes"])==item["checked"]
        assert len(record["omissions"])+item["checked"]==item["total"]
        assert record["usage"]["peak"]<=record["limits"]["window"]
        trace=lines(archive,"traces/"+item["task_id"]+".jsonl")
        for doc,note in record["notes"].items():
            source=nav[doc]
            raw=(archive/source["current_path"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==source["content_hash"]
            e=note["evidence"]
            assert e["text"] in raw.decode().splitlines()[e["start_line"]-1]
            assert e["text"] in body and e["fragment_id"] in body
            assert any(x["event"]=="mcp" and x["args"].get("document_id")==doc
                       and x["args"]["level"]=="L1" for x in trace)
            assert any(x["event"]=="mcp" and x["args"].get("fragment_id")==e["fragment_id"]
                       and x["args"]["level"]=="L2" for x in trace)
    assert [r["topics"] for r in index["reports"]]==[1,2,3]


def test_detector_boundaries(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    c=corpus("case",True)
    for filename in ["x.md.part",".tmp.md","notes.pdf","done.md","done.txt"]:
        c.ws.path("input/"+filename).write_text("test",encoding="utf8")
    c.ws.path("input/empty.md").touch()
    assert set(dict(scan(c)))=={"input/done.txt","input/done.md"}
    with pytest.raises(ValueError):
        queue("../escape")
    c.db.close()


def test_idempotent_publication_and_latest(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    c=corpus("case",True)
    for n in (2,1,2):
        task=unit(c,"period",str(n))
        task.s.update(scope=[dict(document_id="a",current_path="data/a.md")],
            notes={},omissions={"a":"test omission"},started=f"2026-12-18T00:00:0{n}+00:00")
        entry=publish(c,task)
        assert entry["status"]=="partial"
        task.db.close()
    assert len(level0(c)["reports"])==2
    assert open_report(c)[0]["period"]=="2"
    assert "test omission" in open_report(c)[1]
    with pytest.raises(ValueError):
        open_report(c,"../data")
    c.db.close()


def test_schedule_policy(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    c=corpus("case",True)
    class Recorder:
        async def create_schedule(self,name,plan):
            assert name=="itmo-l4-case-topics"
            return plan
    plan=asyncio.run(schedule(Recorder(),"case",45))
    assert plan.policy.overlap==ScheduleOverlapPolicy.SKIP
    assert plan.spec.intervals[0].every.total_seconds()==45
    assert not plan.state.limited_actions
    c.db.close()
