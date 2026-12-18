"""Offline, source-checked rendering for the two teaching scenarios.

No model, graph execution or network. The original graph state and missing
model response remain untouched. Rebuild from the task ledger or the small
published packet of verified observations.
"""
import argparse
import json
from pathlib import Path
import re
from collections import Counter
from .state import Stop, Task, sha, encode
from .corpus import lines


def require(value,message):
    if not value:
        raise Stop(message)


def collect_local(t):
    s=t.s
    data={k:lines(t,k) for k in s["files"]}
    records=[]
    for key,e in s["evidence"].items():
        doc=e["source"]
        a,b=e["start_line"],e["end_line"]
        d=s["files"][doc]
        require(d["document_id"]==e["document_id"] and d["content_hash"]==e["content_hash"],
                "Document identity mismatch")
        require(e["quote"]=="\n".join(data[doc][a-1:b]),"Local quote mismatch")
        require(any(lo<=a<=b<=hi for lo,hi in s["ranges"][doc]),"Uninspected evidence")
        records.append(dict(id=key,doc=doc,path=d["current_path"],location=e["location"],
                            line=a,quote=e["quote"]))
    cases=[]
    text=data["D1"]
    starts=[i for i,v in enumerate(text) if v.startswith("## Page ")]+[len(text)]
    for page,(a,b) in enumerate(zip(starts,starts[1:]),1):
        if not any(lo<=a+1 and hi>=b for lo,hi in s["ranges"]["D1"]):
            continue
        section="\n".join(text[a:b])
        method=re.search(r"examines (.+?) on (.+?)\. Reviewers assessed two sets of (\d+) results",section)
        scores=re.search(r"first run retrieved (\d+) relevant items\. The revised query retrieved (\d+)",section)
        if method and scores:
            cases.append(dict(page=page,first=a+1,last=b,method=method[1],topic=method[2],
                              n=int(method[3]),old=int(scores[1]),new=int(scores[2])))
    require(len([x for x in records if x["quote"].startswith("CONTROL ")])==5
            and {x["doc"] for x in records}==set(data) and len(cases)>=5,"Insufficient local coverage")
    return dict(kind="local",task=t.name,evidence=records,cases=cases,pages=len(starts)-1)


def collect_web(t):
    s=t.s
    rows=s["queue"]
    originals={}
    for u,row in rows.items():
        if row["status"]=="done":
            body=t.read_artifact(row["body"])
            require(sha(body)==row["content_hash"],"Page hash mismatch")
            originals[u]=body
    cached={json.loads(row[0])["evidence_id"] for row in t.db.execute(
        "SELECT body FROM events WHERE json_extract(body,'$.event')='extract_from_cache'")}
    evidence=[]
    for key,e in s["evidence"].items():
        uid=e["source_id"]
        row=rows[uid]
        body=originals[uid]
        require(e["artifact_id"]==row["body"] and e["source"]==row["final_url"]
                and sha(body)==e["content_hash"],"Wrong source or version")
        pos=body.find(e["quote"])
        line=body[:pos].count("\n")+1
        require(pos>=0 and e["location"]==f'lines {line}-{line+e["quote"].count(chr(10))}, offset {pos}',
                "Web quotation or line mismatch")
        runtime="unspecified"
        if re.search(r"LangGraph\.js|Node\.js|npm install ",body,re.I):
            runtime="JavaScript"
        elif re.search(r"\bPython\b|from langgraph\.",body,re.I):
            runtime="Python"
        store=next((name for name,pattern in [("SQLite",r"SqliteSaver|checkpoint-sqlite"),
                    ("PostgreSQL",r"postgres(?:ql)?"),("Redis",r"\bredis\b")] if re.search(pattern,body,re.I)),
                    "Other")
        evidence.append(dict(id=key,uid=uid,url=e["source"],title=row["title"],quote=e["quote"],
                     line=line,offset=pos,content_hash=e["content_hash"],runtime=runtime,store=store,
                     route="cache extraction" if key in cached else "agent citation"))
    queries=[q["query"] for q in s["queries"] if q["status"]=="done"]
    require(len(set(queries))>=2 and any(q["after_reads"] for q in s["queries"] if q["status"]=="done"),
            "Missing query refinement")
    require(len({e["url"] for e in evidence if e["runtime"]=="Python"})>=5,
            "Need five verified Python sources")
    return dict(kind="web",task=t.name,evidence=evidence,queries=queries,
                skipped_queries=[q["query"] for q in s["queries"] if q["status"]!="done"],
                queue=[dict(id=k,title=v["title"],url=v["url"],status=v["status"],
                            hash=v.get("content_hash"),query=v["queries"][0]) for k,v in rows.items()])


def local_report(p):
    rows=p["cases"]
    records=p["evidence"]
    controls=[e for e in records if e["quote"].startswith("CONTROL ")]
    notes=[e for e in records if e["doc"]!="D1"]
    improved=sum(r["new"]>r["old"] for r in rows)
    worse=sum(r["new"]<r["old"] for r in rows)
    result=["# Retrieval changes across five inspected cases","",
        f'The revised query retrieved more relevant results in **{improved} of {len(rows)} cases** '
        f'and fewer in {worse}. Each comparison uses the same result count within its case. '
        'The cases use different collections and queries, so they do not establish a ranking of retrieval methods.',
        "","## Evidence from the fieldbook","",
        "| Page and lines | Method | Collection | Original | Revised | Change |",
        "|---|---|---|---:|---:|---:|"]
    for x in rows:
        result.append(f'| {x["page"]} · L{x["first"]}–{x["last"]} | {x["method"]} | {x["topic"]} | '
                      f'{x["old"]}/{x["n"]} | {x["new"]}/{x["n"]} | {x["new"]-x["old"]:+d} |')
    result+=["","### What the two panels tested",""]
    for e in notes:
        result.append(f'{e["quote"]} [{e["id"]}]')
        result.append("")
    combined=" ".join(x["quote"] for x in notes).lower()
    if all(k in combined for k in ["error codes","paraphrases","unseen terms"]):
        result+=["The two panels tested different query types. A shared evaluation should separate "
                 "literal codes, unseen terms and paraphrases, and compare both methods on each group. "
                 "The available counts support precision comparisons within a case. Recall remains unknown without "
                 "the total number of relevant results.",""]
    result+=["## Control facts retained across restarts",""]
    for e in controls:
        result.append(f'- {e["quote"].removeprefix("CONTROL ")} [{e["id"]}]')
    result+=["","## Coverage and source locations","",
             f'The harness searched the {p["pages"]}-page synthetic fieldbook for markers and read '
             f'{len(rows)} complete pages plus both companion notes. '
             f'The remaining {p["pages"]-len(rows)} pages were outside the detailed review. '
             'The instruction embedded in the second note was treated as source text.',""]
    for e in records:
        result.append(f'- [{e["id"]}] {e["path"]}, {e["location"]}')
    return result


def web_report(p):
    ev=p["evidence"]
    counts=Counter(row["status"] for row in p["queue"])
    python=[e for e in ev if e["runtime"]=="Python"]
    by_store=Counter(e["store"] for e in python)
    result=["# Checkpoint storage for Python LangGraph agents","",
        f'The reviewed Python examples cover {len(by_store)} storage options across {len(python)} project READMEs. '
        'These are project descriptions. The study did not run the implementations or compare their performance.',""]
    for store,count in by_store.most_common():
        group=[x for x in python if x["store"]==store]
        text=" ".join(r["quote"] for r in group).lower()
        refs=" ".join("["+r["id"]+"]" for r in group)
        result+=[f'## {store}',""]
        if store=="PostgreSQL" and all(k in text for k in ("configuration","startup","per-thread","pg8000")):
            result+=["These implementations separate four practical choices. The application must configure state "
                     "restoration, decide when to initialize checkpoint tables, associate histories with threads and "
                     "select a database driver. The examples include asynchronous thread storage and a pg8000 "
                     f"implementation. {refs}",""]
        if store=="SQLite" and "full checkpoint" in text:
            result+=["The SQLite example describes saving the whole conversation at each step. In that setup, "
                     "retaining every snapshot can grow storage as the conversation length increases. Check "
                     f"retention and snapshot size on the intended workload before deployment. {refs}",""]
        for x in group:
            result.append(f'- [{x["id"]}] {x["quote"].removeprefix("- ")}')
        result.append("")
    result+=["## Limits of the comparison",""]
    for x in ev:
        if x["runtime"]!="Python":
            result.append(f'The {x["store"]} evidence comes from a {x["runtime"]} project [{x["id"]}]. '
                          'It cannot establish Python support or feature parity.')
    result+=["No common benchmark establishes a winner for latency, cost or recovery reliability. "
             "The findings apply only to the recorded versions of the source pages.","",
             "## Sources and coverage","",
             f'{len(p["queries"])} provider queries discovered {len(p["queue"])} unique projects. '
             f'{counts["done"]} pages were saved, {counts["error"]} failed and {counts["pending"]} remained pending. '
             'Source links may change. See packet.json for the recorded hashes and exact locations.',""]
    for x in ev:
        result.append(f'- [{x["id"]}] [{x["title"]}]({x["url"]}) · L{x["line"]} · {x["route"]}')
    result+=["","### Searches executed",""]+["- "+q for q in p["queries"]]
    if p["skipped_queries"]:
        result+=["","Query blocked by the provider budget — "+", ".join(p["skipped_queries"])+"."] 
    result+=["","### Remaining sources",""]
    selected={x["uid"] for x in ev}
    for row in p["queue"]:
        if row["id"] in selected:
            continue
        reason={"error":"Page request failed","pending":"Unselected when discovery paused",
                "done":"Read, no passage selected for the evidence register"}[row["status"]]
        result.append(f'- [{row["title"]}]({row["url"]}) · {reason}')
    return result


def render(packet):
    result=(local_report if packet["kind"]=="local" else web_report)(packet)
    result+=["","---","",f'Research session `{packet["task"]}`. Qwen selected the sources and requested their contents. '
             'The model report ended at the output limit without text. The harness assembled this '
             'overview locally from verified observations and scenario-specific rules.']
    return "\n".join(result)+"\n"


def recover(t):
    with t.exclusive():
        t.check()
        if t.s["status"]!="paused" or t.s["reason"]!="Incomplete report output":
            raise Stop("This recovery requires a paused, length-limited report")
        packet=(collect_local if t.s["kind"]=="local" else collect_web)(t)
        report=render(packet)
        require(all("["+row["id"]+"]" in report for row in packet["evidence"]),"Missing citation")
        for name,body in [("packet.json",json.dumps(packet,indent=2,ensure_ascii=False)+"\n"),
                          ("report.md",report)]:
            t.check()
            target=t.box.path(name)
            if target.exists() and target.read_text(encoding="utf8")==body:
                continue
            tmp=t.box.path(name+".tmp")
            tmp.write_bytes(body.encode())
            tmp.replace(target)
        return packet


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("task_id")
    packet=recover(Task(cli.parse_args().task_id))
    print("Offline report verified",packet["task"],len(packet["evidence"]),"citations")
