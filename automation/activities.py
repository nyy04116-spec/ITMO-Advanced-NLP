"""I/O boundary. One worker per corpus serializes updates to the local catalog."""
import asyncio
import functools
import os
from datetime import datetime,timezone
from pathlib import Path
from temporalio import activity
from temporalio.exceptions import ApplicationError
from lab.files import digest
from harness.state import Stop,sha
from navigation.runtime import session
from navigation.ingest import batch
from navigation.model import load,totals
from .topics import review_group
from .store import corpus,unit,level0,refresh,publish,log


def metadata():
    i=activity.info()
    return dict(workflow_id=i.workflow_id,run_id=i.workflow_run_id,activity=i.activity_type,
                attempt=i.attempt,worker_pid=os.getpid())


def tracked(fn):
    @functools.wraps(fn)
    async def wrap(self,data):
        if data["name"]!=self.name:
            raise ApplicationError("Wrong corpus",non_retryable=True)
        async def pulse():
            while True:
                activity.heartbeat()
                await asyncio.sleep(3)
        heartbeat=asyncio.create_task(pulse())
        info=metadata()
        log(self.name,"activity_start",**info)
        try:
            result=await fn(self,data)
            log(self.name,"activity_finish",result=result,**info)
            return result
        except Exception as e:
            log(self.name,"activity_error",error=type(e).__name__,**info)
            raise ApplicationError(type(e).__name__,type=type(e).__name__) from None
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat,return_exceptions=True)
    return wrap


class Activities:
    def __init__(self,name,model,exercise=False):
        self.name=name
        self.model=model
        self.exercise=exercise

    def record(self,t,event,**extra):
        log(self.name,event,task_id=t.name,usage=t.used.copy(),**metadata(),**extra)

    async def checkpoint(self,t,kind):
        if self.exercise and activity.info().attempt==1:
            activity.heartbeat(t.name)
            self.record(t,"restart_point",kind=kind)
            # Only the test controller stops this dedicated worker, after the MCP session closed.
            await asyncio.sleep(60)
            raise RuntimeError("Expected demonstration restart")

    @activity.defn
    @tracked
    async def index_arrival(self,data:dict)->dict:
        c=corpus(self.name)
        key=data["key"]
        t=unit(c,"file",key)
        rel=data["path"]
        incoming=c.ws.path(rel)
        if incoming.parent!=c.ws.path("input") or incoming.suffix.lower() not in (".md",".txt"):
            raise ValueError("Bad input path")
        if sha(rel+"|"+data["hash"])!=key:
            raise ValueError("Bad event key")
        self.record(t,"index_start",source=rel)
        async with session(t,self.model) as rt:
            if key not in t.s["imports"]:
                if incoming.stat().st_size>c.ws.move_limit:
                    raise ValueError("Input exceeds move limit")
                raw=incoming.read_bytes()
                if digest(incoming)!=data["hash"] or not raw.decode("utf8").strip():
                    raise ValueError("Input changed or empty")
                t.reserve(bytes=len(raw))
                # The original stays safe until the catalog, search and receipt are verified.
                stage="input/"+key[:16]+"/"+incoming.name
                tmp=c.ws.path(stage)
                tmp.parent.mkdir(parents=True,exist_ok=True)
                tmp.write_bytes(raw)
                if digest(tmp)!=data["hash"]:
                    raise ValueError("Staging mismatch")
                t.s["imports"][key]=dict(source=rel,path=stage,hash=data["hash"],name=incoming.name,status="pending")
                t.save("staged",source=rel,key=key)
            item=t.s["imports"][key]
            if item["status"]!="done":
                await batch(rt,[key])
        if rel=="input/phrases.md":
            await self.checkpoint(t,"ingestion")
        async with session(t,self.model) as rt:
            item=t.s["imports"][key]
            doc=item["document_id"]
            meta=load(c.ws)[doc]
            if digest(c.ws.path(meta["current_path"]))!=item["hash"]:
                raise ValueError("Source hash mismatch")
            counts=await rt.rpc("level_counts")
            expected=totals(load(c.ws))
            if counts!={"L1":expected["documents"],"L2":expected["fragments"]}:
                raise ValueError("Index mismatch")
            q=meta["title"]
            hits={}
            for level in ("L1","L2"):
                r=await rt.rpc("ranked",method="fulltext",level=level,query=q,document_id=doc,size=1)
                if not r["items"] or r["items"][0]["document_id"]!=doc:
                    raise ValueError("Unconfirmed search result")
                hits[level]=r["items"][0].get("fragment_id",doc)
            c.s.setdefault("registrations",{}).setdefault(doc,datetime.now(timezone.utc).isoformat())
            c.save("registered",document_id=doc,source=rel)
            refresh(c)
            receipt=t.box.path("arrival-"+key[:12]+incoming.suffix)
            if incoming.exists() and digest(incoming)==item["hash"] and not receipt.exists():
                incoming.rename(receipt)
            self.record(t,"indexed",key=key,source=rel,document_id=doc,path=meta["current_path"],
                        counts=counts,query=q,hits=hits)
        return dict(task_id=t.name,document_id=doc,path=meta["current_path"],counts=counts)

    @activity.defn
    @tracked
    async def freeze_scope(self,data:dict)->dict:
        c=corpus(self.name)
        t=unit(c,"period",data["period"])
        if "scope" not in t.s:
            # Also exclude registrations that happened while this first activity waited for a worker.
            registered=c.s.get("registrations",{})
            start=datetime.fromisoformat(data["started"])
            scope=[d for d in level0(c)["documents"] if d["document_id"] in registered and
                   datetime.fromisoformat(registered[d["document_id"]])<=start]
            t.s.update(scope=scope,notes={},omissions={},started=data["started"],cap=data.get("cap"),
                       origin=data.get("origin","manual"))
            t.save("frozen",count=len(scope),period=data["period"])
        self.record(t,"frozen",docs=[d["document_id"] for d in t.s["scope"]],origin=t.s["origin"],
                    reports_excluded=len(level0(c)["reports"]))
        return dict(name=self.name,period=data["period"],task_id=t.name,count=len(t.s["scope"]))

    @activity.defn
    @tracked
    async def analyze_scope(self,data:dict)->dict:
        c=corpus(self.name)
        t=unit(c,"period",data["period"])
        self.record(t,"analysis_start",checked=len(t.s["notes"]))
        docs=t.s["scope"]
        cap=t.s.get("cap")
        if cap is not None:
            for d in docs[cap:]:
                t.s["omissions"][d["document_id"]]="Demonstration document budget exhausted"
            docs=docs[:cap]
            t.save("document_budget",cap=cap)
        checkpoint=False
        try:
            async with session(t,self.model) as rt:
                for i in range(0,len(docs),2):
                    group=[d for d in docs[i:i+2] if d["document_id"] not in t.s["notes"]
                           and d["document_id"] not in t.s["omissions"]]
                    if not group:
                        continue
                    await review_group(rt,group)
                    self.record(t,"progress",checked=len(t.s["notes"]))
                    if (self.exercise and activity.info().attempt==1 and t.s["origin"]=="schedule"
                            and len(docs)==3 and i==0):
                        checkpoint=True
                        break
        except Stop as e:
            if not ("budget" in str(e) or "deadline" in str(e)):
                raise
            for d in docs:
                if d["document_id"] not in t.s["notes"]:
                    t.s["omissions"][d["document_id"]]=str(e)
            t.save("partial",reason=str(e))
        except Exception as e:
            if activity.info().attempt<3:
                raise
            for d in docs:
                if d["document_id"] not in t.s["notes"]:
                    t.s["omissions"][d["document_id"]]="Analysis failed after retries ("+type(e).__name__+")"
            t.save("partial",reason=type(e).__name__)
        if checkpoint:
            await self.checkpoint(t,"analysis")
        return dict(task_id=t.name,checked=len(t.s["notes"]),omitted=len(t.s["omissions"]))

    @activity.defn
    @tracked
    async def publish_report(self,data:dict)->dict:
        c=corpus(self.name)
        t=unit(c,"period",data["period"])
        entry=publish(c,t)
        self.record(t,"publication",report=entry)
        if self.exercise and t.s["origin"]=="limit" and activity.info().attempt==1:
            self.record(t,"injected_failure",after_write=entry["report_id"])
            raise RuntimeError("Injected failure after publication")
        return entry

    def registrations(self):
        return [self.index_arrival,self.freeze_scope,self.analyze_scope,self.publish_report]
