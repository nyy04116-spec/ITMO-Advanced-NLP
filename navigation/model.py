"""Deterministic source schema, consistent join keys and full line coverage."""
from pathlib import Path
import json
import re
from lab.files import digest

CATEGORIES=("storage","retrieval","evaluation","orchestration")


def load(ws):
    file=ws.path("navigation.json")
    return json.loads(file.read_text(encoding="utf8")) if file.exists() else {}


def atomic(ws,name,obj):
    temp=ws.path(name+".part")
    temp.write_bytes((json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode())
    temp.replace(ws.path(name))


def pieces(ws,d):
    path=ws.path(d["current_path"])
    if d["content_hash"]!=digest(path):
        raise ValueError("The frozen source changed")
    return path.read_text(encoding="utf8").splitlines()


def build(ws,d,summary):
    doc=d["document_id"]
    lines=pieces(ws,d)
    if not lines:
        return None,[]
    if not summary.strip() or len(summary)>480:
        raise ValueError("Expected a short nonempty summary")
    starts=[0]
    total=0
    for i,line in enumerate(lines):
        if i and (line.startswith("## ") or i-starts[-1]>=16 or total+len(line)>1100):
            starts.append(i)
            total=0
        total+=len(line)+1
    starts.append(len(lines))
    base={k:d[k] for k in ("document_id","content_hash","current_path","category","title")}
    sections=[]
    fragments=[]
    for n,(a,b) in enumerate(zip(starts,starts[1:]),1):
        fid=f"{doc}:{n:04d}"
        heading=lines[a].lstrip("# ")[:100] or f"Part {n}"
        span=dict(fragment_id=fid,heading=heading,start_line=a+1,end_line=b,position=n)
        sections.append(span)
        fragments.append(dict(**base,**span,level="L2",key=fid,text="\n".join(lines[a:b])))
    if [line for f in fragments for line in f["text"].split("\n")]!=lines:
        raise ValueError("Noncontiguous coverage")
    desc=next((x for x in lines if x and not x.startswith("#")),d["title"])[:240]
    text="\n".join([d["title"],desc,summary,*[s["heading"] for s in sections]])
    l1=dict(**base,level="L1",key=doc,description=desc,summary=summary,text=text,sections=sections)
    return l1,fragments


def select(nav,folder="",doc=""):
    return sorted([v for k,v in nav.items() if (not folder or folder==v["category"])
                   and (not doc or doc==k)],key=lambda r:(r["current_path"],r["document_id"]))


def manifest(nav):
    return [{**{k:d[k] for k in ("document_id","current_path","title","content_hash","category")},
             "l1":d["key"],"fragments":len(d["sections"])} for d in select(nav)]


def totals(nav):
    return dict(documents=len(nav),fragments=sum(len(x["sections"]) for x in nav.values()))


def span_text(ws,d,section):
    data=pieces(ws,d)
    return dict(document_id=d["document_id"],path=d["current_path"],
                **section,text="\n".join(data[section["start_line"]-1:section["end_line"]]))


def page(rows,cursor,size):
    if cursor<0 or not 1<=size<=30:
        raise ValueError("Invalid page")
    end=cursor+size
    return dict(total=len(rows),next=end if end<len(rows) else None,items=rows[cursor:end])
