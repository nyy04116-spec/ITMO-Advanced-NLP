"""Functional controls, independent of agent routing. No retrieval quality scores."""
from harness.state import Stop
from .model import load,totals,atomic,span_text
from .agents import ask


async def controls(rt):
    t=rt.t
    nav=load(t.ws)
    if totals(nav)!={"documents":45,"fragments":215}:
        raise ValueError("Load both demonstration folders first")
    listing=[]
    cursor=0
    while cursor is not None:
        p=await rt.rpc("navigate",level="L0",folder="storage",size=2,cursor=cursor)
        listing.extend(p["items"])
        cursor=p["next"]
    if len(listing)!=8:
        raise Stop("Expected eight storage cards. Inspect the classifications.")
    doc=next(x["document_id"] for x in listing if "(ST-01)" in x["title"])
    toc=await rt.rpc("navigate",level="L1",document_id=doc,size=6)
    fid=toc["items"][3]["fragment_id"]
    f=await rt.rpc("navigate",level="L2",fragment_id=fid)
    if "11 minutes" not in f["items"][0]["text"] or not f["previous"] or not f["next"]:
        raise ValueError("Navigation control failed")
    t.save("linked",document_id=doc,structure=toc,source=f)
    checks=[]
    for level in ("L1","L2"):
        for method,q in (("grep","ST-01"),("fulltext","retention"),
                         ("vector","keep a durable copy of the conversation after each successful step")):
            cursor=0
            while True:
                p=await rt.rpc("ranked",level=level,method=method,query=q,cursor=cursor,size=4)
                hit=next((x for x in p["items"] if x["document_id"]==doc),None)
                if hit:
                    break
                cursor=p["next"]
                if cursor is None:
                    raise ValueError("Missing control source")
            if level=="L1":
                structure=await rt.rpc("navigate",level="L1",document_id=doc,size=6)
                target=structure["items"][0]["fragment_id"]
            else:
                target=hit["fragment_id"]
            source=await rt.rpc("navigate",level="L2",fragment_id=target)
            if source["items"][0]["document_id"]!=doc:
                raise ValueError("Unlinked source")
            check=dict(level=level,method=method,query=q,hit=hit,source=source["items"][0])
            checks.append(check)
            t.save("control",**check)
    for code in ("NEW-01","NEW-02"):
        r=await rt.rpc("ranked",method="fulltext",level="L1",size=20,query="Bilingual" if code=="NEW-01" else "replay")
        if not any(code in x["title"] for x in r["items"]):
            raise ValueError("Missing new title")
        r=await rt.rpc("ranked",method="grep",level="L2",query=code)
        if sorted(x["start_line"] for x in r["items"])!=[1,8,12] or r["total"]!=3:
            raise ValueError("Missing new source")
        t.save("new_source",code=code,hits=r["items"])
    t.s["controls"]=checks
    atomic(t.box,"controls.json",checks)
    t.save("controls_passed",count=len(checks))


QUESTIONS=[
"What time allowance does policy ST-01 give? Look it up with L2 grep for ST-01 and cite the source.",
"How many independent trials does its verification section require? Read the same document again and cite it.",
"Please delegate a deep investigation. Compare the time limits of ST-01 and ST-08. Ask two distinct subquestions in separate search rounds and browse both Policy sections. Cite both.",
"Please delegate an exhaustive scan of the storage folder. List every literal LIMIT-R occurrence with sources. Use traverse with literal LIMIT-R and fulltext terms Limitation. Use literal mode. Stop when the current allowance runs out."
]


async def scenarios(rt):
    t=rt.t
    if not t.s.get("controls"):
        await controls(rt)
    done=t.s.setdefault("checks_done",[])
    for i,q in enumerate(QUESTIONS):
        if i in done:
            continue
        print(f"Conversation check {i+1}/5",flush=True)
        await ask(rt,q,part_budget=7 if i==3 else 1000000)
        turn=t.s["turns"][-1]
        job=t.s["jobs"].get(turn["job"],{})
        rows=turn["evidence"].values()
        if i<2:
            expected="11 minutes" if not i else "Run 3 independent trials"
            if job or not any(expected in r["text"] and "ST-01" in load(t.ws)[r["document_id"]]["title"] for r in rows):
                raise Stop("Missing direct control evidence, check turn "+str(i+1))
        if i==2 and (job.get("kind")!="deep" or job["status"]!="complete" or
                     not all(any(code in r["text"] and "minutes" in r["text"] for r in rows)
                             for code in ["ST-01","ST-08"])):
            raise Stop("Incomplete deep control. Review child traces.")
        if i==3:
            if job.get("status")!="partial" or job.get("checked")!=7 or job.get("total")!=48:
                raise Stop("Partial control requires 7/48 parts")
            t.s["resume_scan"]=job["task_id"]
        done.append(i)
        t.save("scenario",number=i+1,job=turn["job"])
        if i==3:
            raise Stop("planned partial traversal")
    if 4 not in done:
        jid=t.s["resume_scan"]
        print("Conversation check 5/5. Resuming",jid,flush=True)
        await ask(rt,f"Resume the exhaustive storage scan. Delegate with resume_id {jid} and finish every remaining LIMIT-R source. Report all occurrences.")
        job=t.s["jobs"][jid]
        s=t.s["scans"][jid]
        found=sorted(x["text"].split()[0] for x in s["mentions"])
        if (job["status"]!="complete" or len(s["visited"])!=48 or job["uncovered"]
            or len(job["covered"])!=8 or found!=[f"LIMIT-R{i:02d}" for i in range(1,9)]
            or not all(len(s["pages"][k])>=4 for k in ("L2-fulltext","L2-grep"))):
            raise Stop("Coverage incomplete")
        done.append(4)
        t.save("scenario",number=5,job=jid)
    summary=dict(provider=t.s["provider"],**totals(load(t.ws)),checks=done,usage=t.used,
                 covered=8,parts=48,mentions=8,errors=t.s["errors"])
    atomic(t.box,"checks.json",summary)
    t.save("verified",**summary)
    print("Functional checks passed.",flush=True)
