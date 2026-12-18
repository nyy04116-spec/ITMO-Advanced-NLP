"""Offline audit of the submitted course run. No model, private databases or ES needed."""
import hashlib
import json
from pathlib import Path
from .scan import render_scan

ROOT=Path(__file__).resolve().parents[1]
LIVE=ROOT/"evidence/lab3-live"


def require(condition,message):
    if not condition:
        raise ValueError(message)


def review():
    def read(name):
        return json.loads((LIVE/name).read_text(encoding="utf8"))
    def rows(name):
        return [json.loads(line) for line in (LIVE/name).read_text(encoding="utf8").splitlines()]
    docs=read("L0.json")
    l1=read("L1.json")
    fragments=rows("L2.jsonl")
    l2={r["fragment_id"]:r for r in fragments}
    session=read("session.json")
    events=rows("trace.jsonl")
    old=ROOT/"evidence/live/workspace"
    originals=json.loads((old/"catalog.json").read_text(encoding="utf8"))
    sources={key:old/d["current_path"] for key,d in originals.items() if d["indexing_status"]!="empty"}
    files={hashlib.sha256(f.read_bytes()).hexdigest():f for f in (ROOT/"fixtures/lab3").glob("*/*.md")}
    require(len(docs)==len(l1)==45 and len(l2)==len(fragments)==215,"Unexpected corpus size")
    storage=set()
    for d in docs:
        doc=d["document_id"]
        meta=l1[doc]
        f=sources[doc] if doc in sources else files[d["content_hash"]]
        require(hashlib.sha256(f.read_bytes()).hexdigest()==d["content_hash"]==meta["content_hash"],"Hash mismatch")
        lines=f.read_text(encoding="utf8").splitlines()
        pos=1
        for section in meta["sections"]:
            frag=l2[section["fragment_id"]]
            require(doc==frag["document_id"] and frag["path"]==d["current_path"],"Bad link")
            require(frag["start_line"]==pos and all(frag[k]==v for k,v in section.items()),"Position mismatch")
            require(frag["text"]=="\n".join(lines[pos-1:frag["end_line"]]),"Source mismatch")
            pos=frag["end_line"]+1
            if d["category"]=="storage":
                storage.add(frag["fragment_id"])
        require(pos==len(lines)+1,"Unindexed tail")
    early,final=read("partial.json"),read("complete.json")
    visits=[e["ref"] for e in events if e["event"]=="visited"]
    require(early["visited"]==visits[:7] and final["visited"]==visits,"Incorrect visit log")
    require(len(visits)==len(storage)==48 and {r["fragment_id"] for r in visits}==storage,"Duplicate or skipped visit")
    require(not final["uncovered"] and not final["errors"] and final["status"]=="complete","Incomplete scan")
    require(all([p["offset"] for p in final["pages"][k]]==[0,2,4,6] for k in ("L2-grep","L2-fulltext")),"Missing search page")
    require(len(final["mentions"])==8,"Missing marker")
    for n,m in enumerate(final["mentions"],1):
        part=l2[m["fragment_id"]]
        require(m["document_id"]==part["document_id"] and m["start_line"]==m["end_line"]==12
                and m["text"]==part["text"].splitlines()[12-part["start_line"]]
                and m["text"].startswith(f"LIMIT-R{n:02d} "),"Incorrect occurrence")
    job=next(j for j in session["jobs"].values() if j["kind"]=="exhaustive")
    require(job["evidence"]==final["mentions"],"Child result mismatch")
    require(len(session["turns"])==5,"Expected five recorded turns")
    lines=["# Lab 3 · Source audit", "",
           "This independent local rendering uses the saved trace and source files. "
           "The [session](session.json) retains the original Qwen texts, including the off-topic replies in turns 4 and 5.",
           "", "## Direct questions and comparison", ""]
    for turn,key,expect in [(1,"E6","11 minutes"),(2,"E7","3 independent trials"),(3,"E6","11 minutes"),(3,"E14","32 minutes")]:
        t=session["turns"][turn-1]
        ref=t["evidence"][key]
        part=l2[ref["fragment_id"]]
        require(expect in part["text"] and expect in t["model_text"] and key in t["model_text"],"Missing citation")
        lines.append(f'- Turn {turn} [{key}] · {part["text"].splitlines()[-1]} '
                     f'(\u0060{part["fragment_id"]}\u0060, lines {part["start_line"]}–{part["end_line"]})')
    lines.extend(["","The restore drill allows 21 more minutes than the snapshot exercise.",
                  "", "## Storage scan", "",
                  "The first pass covered 7 of 48 parts and found LIMIT-R01. The resumed pass read the remaining 41 parts. "
                  "The checked set matches all storage fragment IDs. Both L2 searches reached offsets 0, 2, 4 and 6.",
                  "", "The main model repeated an earlier time-limit answer in the last two turns. The list below comes from the exhaustive child's validated records.",
                  "",render_scan(job),"","[Partial coverage](partial.json) · [Complete coverage](complete.json) · [Raw trace](trace.jsonl)",""])
    return "\n".join(lines)


if __name__=="__main__":
    (LIVE/"review.md").write_bytes(review().encode())
