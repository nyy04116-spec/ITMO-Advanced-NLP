"""Filesystem detection, Temporal Schedule operations and Worker startup."""
import asyncio
from datetime import timedelta
import os
import time
from temporalio.client import (Client,Schedule,ScheduleActionStartWorkflow,ScheduleState,
    ScheduleIntervalSpec,ScheduleSpec,SchedulePolicy,ScheduleOverlapPolicy)
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.worker import Worker
from harness.state import sha
from lab.files import digest
from .flows import FileArrival,TopicPeriod
from .store import queue,corpus,log

TARGET="127.0.0.1:17233"


async def connect():
    return await Client.connect(TARGET)


def scan(c):
    for f in sorted(c.ws.path("input").iterdir()):
        if f.name.startswith(".") or f.suffix.lower() not in (".md",".txt"):
            continue
        try:
            rel="input/"+f.name
            path=c.ws.path(rel)
            st=path.stat()
            if path.is_file() and 0<st.st_size<=c.ws.move_limit:
                yield rel,(st.st_size,st.st_mtime_ns)
        except (OSError,ValueError):
            continue


async def submit(client,name,rel,checksum):
    key=sha(rel+"|"+checksum)
    wid=queue(name)+"-file-"+key[:24]
    event=dict(name=name,key=key,path=rel,hash=checksum)
    try:
        handle=await client.start_workflow(FileArrival.run,event,id=wid,task_queue=queue(name),
            id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY)
        log(name,"detected",source=rel,workflow_id=wid,run_id=handle.first_execution_run_id,key=key)
    except WorkflowAlreadyStartedError:
        log(name,"duplicate",source=rel,workflow_id=wid,key=key)
    return wid


async def detect(client,name,delay=1.0):
    if delay<0.1:
        raise ValueError("Use a positive stability interval")
    c=corpus(name)
    prior={}
    submitted=set()
    log(name,"detector_start")
    try:
        while True:
            current=dict(scan(c))
            for rel,sig in current.items():
                if prior.get(rel)!=sig or (rel,sig) in submitted:
                    continue
                try:
                    f=c.ws.path(rel)
                    checksum=digest(f)
                    st=f.stat()
                    if sig!=(st.st_size,st.st_mtime_ns):
                        continue
                    await submit(client,name,rel,checksum)
                    submitted.add((rel,sig))
                except FileNotFoundError:
                    continue
            submitted.intersection_update(current.items())
            prior=current
            await asyncio.sleep(delay)
    finally:
        c.db.close()


async def schedule(client,name,seconds,limit=0):
    if seconds<5:
        raise ValueError("Use an interval of at least five seconds")
    spec=ScheduleIntervalSpec(every=timedelta(seconds=seconds),
        offset=timedelta(seconds=(int(time.time())+5)%seconds))
    schedule_id=queue(name)+"-topics"
    action=ScheduleActionStartWorkflow(TopicPeriod.run,dict(name=name,origin="schedule"),
        id=schedule_id+"-period",task_queue=queue(name))
    plan=Schedule(action=action,spec=ScheduleSpec(intervals=[spec]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
        state=ScheduleState(limited_actions=bool(limit),remaining_actions=limit))
    handle=await client.create_schedule(schedule_id,plan)
    log(name,"scheduled",schedule_id=schedule_id,interval=seconds,overlap="SKIP",limit=limit)
    return handle


async def run_worker(name,fixture=False,exercise=False):
    from .activities import Activities
    from .topics import Practice
    from navigation.runtime import live_model
    model=Practice(responses=[]) if fixture else live_model()
    os.environ.pop("QWEN_API_KEY",None)
    worker=Worker(await connect(),task_queue=queue(name),workflows=[FileArrival,TopicPeriod],
                  activities=Activities(name,model,exercise).registrations(),
                  max_concurrent_activities=1,max_concurrent_activity_task_polls=1,
                  max_heartbeat_throttle_interval=timedelta(seconds=3))
    log(name,"worker_start",worker_pid=os.getpid(),provider=getattr(model,"model_name","fixture"))
    await worker.run()
