"""One-command Windows experiment. The detector and Schedule launch the actual work."""
import argparse
import asyncio
from contextlib import contextmanager,suppress
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from .history import capture
from .control import connect,detect,schedule,submit,TARGET
from .flows import TopicPeriod
from .store import base,corpus,queue,events,log,level0,open_report
from lab.local_node import local_node
from lab.qwen import credentials
from lab.files import digest


@contextmanager
def service():
    root=Path(".temporal")
    root.mkdir(exist_ok=True)
    exe=os.getenv("TEMPORAL_CLI")
    local=Path("../../work/temporal/temporal.exe")
    if not exe:
        exe=str(local) if local.exists() else "temporal"
    with (root/"service.log").open("ab") as output:
        proc=subprocess.Popen([exe,"server","start-dev","--ip","127.0.0.1","--port",TARGET.split(":")[1],
                    "--headless","--db-filename",str(root/"service.db")],stdout=output,
                    stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
        try:
            yield proc
        finally:
            stop(proc)


def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=15)


async def wait_until(check,timeout=300):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=check()
        if value:
            return value
        await asyncio.sleep(.4)
    raise TimeoutError("Demo condition did not complete")


async def demo(name,token,seconds,service_process):
    c=corpus(name,create=True)
    if events(name):
        raise ValueError("Choose a fresh demo name")
    print("Corpus",name,flush=True)
    for _ in range(50):
        if service_process.poll() is not None:
            raise RuntimeError("Local Temporal service stopped")
        try:
            client=await asyncio.wait_for(connect(),3)
            break
        except Exception:
            await asyncio.sleep(.5)
    else:
        raise TimeoutError("Temporal not ready")
    def launch():
        env=dict(os.environ)
        cmd=[sys.executable,"-u","-m","automation.cli","worker",name,"--exercise"]
        if token:
            env["QWEN_API_KEY"]=token
        else:
            cmd.append("--fixture")
        with (base(name)/"worker.log").open("ab") as out:
            return subprocess.Popen(cmd,env=env,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
    def put(source):
        f=Path("fixtures/lab4")/source
        temp=c.ws.path("input/"+f.name+".part")
        temp.write_bytes(f.read_bytes())
        temp.rename(c.ws.path("input/"+f.name))
        log(name,"arrival",path="input/"+f.name)
    def find(event,**match):
        if worker.poll() is not None:
            raise RuntimeError("Worker exited")
        if watcher.done():
            watcher.result()
        return next((e for e in events(name) if e["event"]==event and
                    all(e.get(k)==v for k,v in match.items())),None)
    async def joined(event):
        handle=client.get_workflow_handle(event["workflow_id"],run_id=event["run_id"])
        return await asyncio.wait_for(handle.result(),300)
    async def restart(kind):
        nonlocal worker
        point=await wait_until(lambda:find("restart_point",kind=kind))
        print("Restarting the dedicated Worker during",kind,flush=True)
        stop(worker)
        log(name,"worker_stopped",kind=kind,workflow_id=point["workflow_id"],task_id=point["task_id"])
        worker=launch()
    async def halt_watch():
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
    worker=launch()
    put("seed/snapshots.md")
    watcher=asyncio.create_task(detect(client,name,.5))
    handle=None
    try:
        print("Checking automatic ingestion and detector restart...",flush=True)
        initial=await wait_until(lambda:find("detected",source="input/snapshots.md"))
        await joined(initial)
        await halt_watch()
        put("arrivals/phrases.md")
        watcher=asyncio.create_task(detect(client,name,.5))
        p=await wait_until(lambda:find("detected",source="input/phrases.md"))
        await submit(client,name,"input/phrases.md",digest(Path("fixtures/lab4/arrivals/phrases.md")))
        await restart("ingestion")
        await joined(p)
        put("arrivals/restoration.md")
        await joined(await wait_until(lambda:find("detected",source="input/restoration.md")))
        print("Testing a one-document limit and a failure after publication...",flush=True)
        partial=await client.execute_workflow(TopicPeriod.run,dict(name=name,origin="limit",cap=1),
                     id=queue(name)+"-limit",task_queue=queue(name))
        if partial["status"]!="partial" or partial["checked"]!=1:
            raise ValueError("Partial report validation failed")
        print("Creating a real two-period Temporal Schedule...",flush=True)
        handle=await schedule(client,name,seconds,limit=2)
        first=await wait_until(lambda:find("frozen",origin="schedule"),seconds+60)
        await handle.pause(note="Hold the growth experiment until the new file is searchable")
        log(name,"schedule_paused",schedule_id=handle.id)
        await restart("analysis")
        before=await joined(first)
        print("First scheduled report:",before["status"],before["checked"],flush=True)
        put("growth/solar.md")
        await joined(await wait_until(lambda:find("detected",source="input/solar.md")))
        await handle.unpause(note="New topic indexed")
        log(name,"schedule_resumed",schedule_id=handle.id)
        print("Waiting for the next scheduled period...",flush=True)
        second=await wait_until(lambda:next((x for x in events(name) if x["event"]=="frozen"
              and x["origin"]=="schedule" and x["workflow_id"]!=first["workflow_id"]),None),seconds+90)
        after=await joined(second)
        print("Second scheduled report:",after["status"],after["checked"],flush=True)
        info=(await handle.describe()).info
        clock=[dict(scheduled=a.scheduled_at.isoformat(),started=a.started_at.isoformat(),
                    workflow_id=a.action.workflow_id,run_id=a.action.first_execution_run_id)
                    for a in info.recent_actions]
        log(name,"schedule_history",schedule_id=handle.id,actions=clock,count=info.num_actions,
            skipped=info.num_actions_skipped_overlap)
        for record in [partial,before,after]:
            entry,body=open_report(c,record["report_id"])
            log(name,"open_from_l0",report=entry,bytes=len(body.encode()))
        if (before["checked"],after["checked"])!=(3,4) or len(level0(c)["reports"])!=3:
            raise ValueError("Review coverage")
        if {x["run_id"] for x in clock}!={first["run_id"],second["run_id"]}:
            raise ValueError("Schedule run mismatch")
        if "solar" not in open_report(c)[1].lower():
            raise ValueError("New topic missing")
        count=await capture(client,name)
        print("Captured service histories for",count,"workflows.",flush=True)
        from .archive import export
        export(name)
        print("DONE. Evidence saved in",base(name),flush=True)
    finally:
        stop(worker)
        await halt_watch()
        if handle:
            await handle.pause(note="End of demonstration")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--fixture",action="store_true")
    p.add_argument("--interval",type=int,default=20)
    p.add_argument("--name")
    args=p.parse_args()
    name=args.name or ("practice-" if args.fixture else "course-")+uuid.uuid4().hex[:8]
    token=None if args.fixture else credentials()
    os.environ.pop("QWEN_API_KEY",None)
    with service() as proc,local_node(Path(".temporal")):
        asyncio.run(demo(name,token,args.interval,proc))


if __name__=="__main__":
    main()
