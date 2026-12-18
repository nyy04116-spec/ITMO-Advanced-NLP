"""Validate the teaching run using the public records, then export a bounded allowlist."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from .store import base,corpus,level0,events,open_report
from harness.state import encode


def check(ok,message):
    if not ok:
        raise ValueError(message)


def audit(index,records,files):
    def all_of(event,**filters):
        return [r for r in records if r["event"]==event and all(r.get(k)==v for k,v in filters.items())]
    docs=index["documents"]
    ids={d["document_id"] for d in docs}
    check(len(docs)==len(ids)==4,"Expected four unique source documents")
    check(len(all_of("detector_start"))>=2 and len(all_of("duplicate"))>=1,"Missing detector restart or duplicate")
    hits=all_of("indexed")
    check({e["document_id"] for e in hits}==ids and all(e["hits"]["L1"]==e["document_id"]
        and e["hits"]["L2"].startswith(e["document_id"]+":") for e in hits),"Index confirmation")
    for d in docs:
        check(hashlib.sha256(files[d["current_path"]]).hexdigest()==d["content_hash"],"Changed source")
    reports=index["reports"]
    check(len(reports)==len({r["period"] for r in reports})==3,"Duplicate report")
    partial,before,after=reports
    check([(r["status"],r["checked"],r["total"]) for r in reports]==[
        ("partial",1,3),("complete",3,3),("complete",4,4)],"Report coverage")
    check(index["latest"]==after["report_id"],"Stale latest pointer")
    for r in reports:
        check(hashlib.sha256(files[r["path"]]).hexdigest()==r["hash"],"Report mismatch")
        check(r["status"].upper() in files[r["path"]].decode(),"Missing status")
        check(any(x["report"]==r for x in all_of("open_from_l0")),"Report did not open via L0")
    check("solar" not in files[before["path"]].decode().lower() and
          "solar" in files[after["path"]].decode().lower(),"New topic not isolated")
    actions=all_of("schedule_history")[-1]["actions"]
    check(len(actions)==2 and {a["workflow_id"] for a in actions}=={before["period"],after["period"]},"Schedule mismatch")
    for a in actions:
        frozen=all_of("frozen",workflow_id=a["workflow_id"],run_id=a["run_id"])[0]
        check(set(frozen["docs"])<=ids and frozen["reports_excluded"]>=1,"Source-only scope")
        r=next(x for x in reports if x["period"]==a["workflow_id"])
        check(len(frozen["docs"])==r["total"] and all(doc in files[r["path"]].decode() for doc in frozen["docs"]),"Missing document")
    for kind,event in [("ingestion","index_start"),("analysis","analysis_start")]:
        marker=all_of("restart_point",kind=kind)[0]
        resume=all_of(event,run_id=marker["run_id"],task_id=marker["task_id"],attempt=2)[0]
        check(marker["worker_pid"]!=resume["worker_pid"] and
              resume["usage"]["steps"]==marker["usage"]["steps"]>0 and
              resume["usage"]["tokens"]==marker["usage"]["tokens"],"Harness spending reset")
        if kind=="analysis":
            check(resume["checked"]==2,"Lost completed packet")
    retry=all_of("publication",workflow_id=partial["period"])
    check([r["attempt"] for r in retry]==[1,2] and retry[0]["report"]==retry[1]["report"]==partial,
          "Failed publication was not idempotent")
    return dict(documents=len(ids),scheduled_periods=len(actions),partial_reports=1,
                worker_restarts=2,unique_reports=len(reports),latest=index["latest"])


def export(name):
    c=corpus(name)
    records=events(name)
    index=level0(c)
    provider=next(x["provider"] for x in records if x["event"]=="worker_start")
    files={entry["path"]:c.ws.path(entry["path"]).read_bytes() for entry in index["reports"]}
    for d in index["documents"]:
        files[d["current_path"]]=c.ws.path(d["current_path"]).read_bytes()
    result=audit(index,records,files)
    result.update(provider=provider,corpus=name)
    for path in ("L0.json","catalog.json","manifest.json","navigation.json"):
        files[path]=c.ws.path(path).read_bytes()
    files["automation.jsonl"]=(base(name)/"automation.jsonl").read_bytes()
    files["history.jsonl"]=(base(name)/"history.jsonl").read_bytes()
    history=[json.loads(line) for line in files["history.jsonl"].splitlines()]
    check(len({e["run_id"] for e in history if e["event"]=="WORKFLOW_EXECUTION_COMPLETED"})==7,
          "Expected four arrivals, one limited analysis and two scheduled reports")
    check(all(e["max_attempts"]==3 for e in history if "max_attempts" in e),"Retry policy mismatch")
    check(all(max(e.get("input_bytes",0),e.get("result_bytes",0))<2048 for e in history),
          "Unexpectedly large activity data")
    stages={}
    for task_id in sorted({e["task_id"] for e in records if "task_id" in e}):
        folder=Path(".lab2")/task_id
        state=json.loads((folder/"status.json").read_text(encoding="utf8"))
        stages[task_id]=dict(usage=state["usage"],limits=state["limits"],
                             notes=state.get("notes",{}),omissions=state.get("omissions",{}))
        files["traces/"+task_id+".jsonl"]=(folder/"trace.jsonl").read_bytes()
    result["tasks"]=stages
    files["checks.json"]=(json.dumps(result,ensure_ascii=False,indent=2)+"\n").encode()
    for raw in files.values():
        if re.search(rb"(?i)bearer\s+\S+|QWEN_API_KEY|[a-z]:[\\/]+(?:users|codex)|https?://10\.\d+\.|sk-[\w-]{24,}",raw):
            raise ValueError("Review private data")
    out=Path("evidence")/("lab4-fixture" if provider=="fixture" else "lab4-live")
    if out.exists() and json.loads((out/"checks.json").read_text(encoding="utf8"))["corpus"]!=name:
        out=out.with_name(out.name+"-"+name)
    for path,raw in files.items():
        dst=out/path
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_bytes(raw)
    print("Checked and archived",out)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    export(parser.parse_args().name)
