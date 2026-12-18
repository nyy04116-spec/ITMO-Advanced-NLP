"""Export only the completed, known teaching exercise. Never copy databases, environment or logs."""
import json
import re
import argparse
from pathlib import Path
from .runtime import task
from .model import load,manifest,span_text,totals,select
from harness.state import encode


def archive(t):
    s=t.s
    if s.get("checks_done")!=list(range(5)) or s["status"]!="ready":
        raise ValueError("Complete the demo before exporting")
    nav=load(t.ws)
    if totals(nav)!={"documents":45,"fragments":215} or len(s["imports"])!=34 or any(
         not x["source"].startswith(("fixtures/lab3/initial/","fixtures/lab3/later/"))
         for x in s["imports"].values()):
        raise ValueError("Only the teaching corpus can be exported")
    name="lab3-fixture" if s["provider"]=="fixture" else "lab3-live"
    out=Path("evidence")/name
    events=[json.loads(x[0]) for x in t.db.execute("SELECT body FROM events ORDER BY id")]
    ingested=[e for e in events if e["event"]=="ingested"]
    initial=next(e["manifest"] for e in ingested if e["after"]["documents"]==43)
    if not any(e["before"]==e["after"] and e["after"]["documents"]==45 for e in ingested):
        raise ValueError("Missing repeat check")
    visits=[x["ref"]["fragment_id"] for x in events if x["event"]=="visited" and x["job"]==s["resume_scan"]]
    if len(visits)!=48 or len(set(visits))!=48:
        raise ValueError("Duplicated or missing visit")
    for e in events:
        if e.get("failed") and re.search(r"(?i)[a-z]:[\\/]",e.get("preview","")):
            e["preview"]="Failed tool call. Local path omitted from public trace."
        if e["agent"]=="exhaustive" and e.get("name") in {"search","ranked"}:
            raise ValueError("Unexpected ranking")
    def dump(obj):
        return json.dumps(obj,indent=2,ensure_ascii=False)+"\n"
    ledger={k:s[k] for k in ("provider","usage","limits","actual_window","jobs","turns","errors","checks_done")}
    layers=[span_text(t.ws,d,x) for d in select(nav) for x in d["sections"]]
    data={"session.json":dump(ledger),"trace.jsonl":"".join(encode(x)+"\n" for x in events),
          "initial.json":t.box.path(initial).read_text(encoding="utf8"),
          "catalog.json":dump(t.ws.documents()),"L0.json":dump(manifest(nav)),
          "L1.json":dump(nav),"L2.jsonl":"".join(encode(x)+"\n" for x in layers),
          "controls.json":dump(s["controls"])}
    for state in ("partial","complete"):
        path=f'coverage-{s["resume_scan"]}-{state}.json'
        data[state+".json"]=t.box.path(path).read_text(encoding="utf8")
    for content in data.values():
        if re.search(r"(?i)bearer\s+\S+|QWEN_API_KEY|[A-Z]:[\\/]|https?://10\.\d+\.|sk-[\w-]{24,}",content):
            raise ValueError("Manual privacy review required")
    out.mkdir(parents=True,exist_ok=True)
    for path,text in data.items():
        (out/path).write_bytes(text.encode())
    print("Saved",out)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("corpus")
    archive(task(cli.parse_args().corpus))
