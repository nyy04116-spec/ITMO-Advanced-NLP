"""Durable activity data lives next to the Lab 2 harness, outside Temporal history."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
from harness.state import encode,sha
from lab.files import digest
from navigation.runtime import task
from navigation.model import load,atomic,manifest,totals


def safe(name):
    if not re.fullmatch("[a-z][a-z0-9-]{0,22}",name):
        raise ValueError("Use a short lower-case corpus name")
    return name


def queue(name):
    return "itmo-l4-"+safe(name)


def base(name):
    return Path(".lab2")/("nav-auto-"+safe(name))


def corpus(name,create=False):
    new=create and not (base(name)/"task.db").exists()
    t=task("auto-"+safe(name),create=new,carry=False)
    if new:
        refresh(t)
    return t


def unit(c,role,key):
    name=role+"-"+sha(c.name+"|"+key)[:24]
    new=not Path(".lab2","nav-"+name,"task.db").is_file()
    t=task(name,create=new,carry=False)
    t.ws=c.ws
    if new:
        t.s.update(index=c.s["index"],parent=c.name,operation=key)
        t.save("activity_task",parent=c.name,key=key)
    return t


def log(name,event,**data):
    row=dict(time=datetime.now(timezone.utc).isoformat(),event=event,**data)
    with (base(name)/"automation.jsonl").open("ab") as out:
        out.write((encode(row)+"\n").encode())


def events(name):
    file=base(name)/"automation.jsonl"
    return [json.loads(x) for x in file.read_text(encoding="utf8").splitlines()] if file.is_file() else []


def level0(c):
    path=c.ws.path("L0.json")
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {"reports":[]}


def refresh(c,entry=None):
    l0=level0(c)
    nav=load(c.ws)
    l0.update(documents=manifest(nav),counts=totals(nav))
    if entry:
        existing=next((r for r in l0["reports"] if r["period"]==entry["period"]),None)
        if existing and entry!=existing:
            raise ValueError("Conflicting publication for a period")
        if not existing:
            l0["reports"].append(entry)
    l0["reports"].sort(key=lambda r:(r["started"],r["period"]))
    l0["latest"]=l0["reports"][-1]["report_id"] if l0["reports"] else None
    atomic(c.ws,"L0.json",l0)
    return l0


def open_report(c,report_id="latest"):
    index=level0(c)
    if report_id=="latest":
        report_id=index["latest"]
    entry=next((r for r in index["reports"] if r["report_id"]==report_id),None)
    if not entry:
        raise ValueError("Unknown report ID")
    path=c.ws.path(entry["path"])
    if digest(path)!=entry["hash"]:
        raise ValueError("Report hash mismatch")
    return entry,path.read_text(encoding="utf8")


def publish(c,t):
    scope=t.s["scope"]
    ledger=t.s["notes"]
    missing=[d for d in scope if d["document_id"] not in ledger]
    status="partial" if missing or t.s["omissions"] else "complete"
    rid="topics-"+sha(t.s["operation"])[:18]
    path="data/_reports/"+rid+".md"
    groups={}
    for d in scope:
        note=ledger.get(d["document_id"])
        if note:
            groups.setdefault(note["topic"].strip().casefold(),[]).append((d,note))
    lines=["# Corpus topics", "", f'Run started {t.s["started"]}',"",
           f'Period \x60{t.s["operation"]}\x60', "",
           f'**{status.upper()}** · {len(ledger)} of {len(scope)} documents reviewed · {len(groups)} topics',
           "", "Scope includes source documents registered at the start of this run. Generated reports are excluded."]
    for members in groups.values():
        lines+=["","## "+members[0][1]["topic"],""]
        for description in dict.fromkeys(n["description"] for _,n in members):
            lines.extend([description,""])
        for d,n in members:
            e=n["evidence"]
            dest="../"+d["current_path"].split("/",1)[1].replace(" ","%20")
            lines+=["- ["+d["title"]+"]("+dest+") · \x60"+d["document_id"]+"\x60",
                    "  - \x60"+d["current_path"]+"\x60 · \x60"+e["fragment_id"]+f'\x60 · lines {e["start_line"]}–{e["end_line"]}',
                    "  - "+e["text"].replace("\n"," ")]
    lines+=["","## Coverage notes",""]
    if not missing and not t.s["omissions"]:
        lines.append("All frozen sources have an L1 review and a verified L2 excerpt.")
    for d in missing:
        reason=t.s["omissions"].get(d["document_id"],"Missing source review")
        lines.append(f'- \x60{d["current_path"]}\x60 — {reason}')
    content=("\n".join(lines)+"\n").encode()
    f=c.ws.path(path)
    f.parent.mkdir(parents=True,exist_ok=True)
    if f.exists() and f.read_bytes()!=content:
        raise ValueError("Conflicting report file")
    if not f.exists():
        tmp=c.ws.path(path+".part")
        tmp.write_bytes(content)
        os.replace(tmp,f)
    entry=dict(report_id=rid,period=t.s["operation"],started=t.s["started"],path=path,
               hash=digest(f),status=status,checked=len(ledger),total=len(scope),topics=len(groups),
               task_id=t.name,kind="topic_report")
    refresh(c,entry)
    return entry
