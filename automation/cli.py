import argparse
import asyncio
import json
from .store import corpus,level0,open_report,queue
from .control import connect,detect,run_worker,schedule


async def run():
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=["init","detect","worker","schedule","pause","resume","stop","status","open"])
    p.add_argument("name")
    p.add_argument("--interval",type=int,default=120)
    p.add_argument("--fixture",action="store_true")
    p.add_argument("--exercise",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--report",default="latest")
    a=p.parse_args()
    c=corpus(a.name,create=a.operation=="init")
    if a.operation=="init":
        print(c.ws.path("input"))
        return
    if a.operation=="open":
        print(open_report(c,a.report)[1])
        return
    if a.operation=="worker":
        await run_worker(a.name,a.fixture,a.exercise)
        return
    client=await connect()
    handle=client.get_schedule_handle(queue(a.name)+"-topics")
    if a.operation=="detect":
        await detect(client,a.name)
    elif a.operation=="schedule":
        await schedule(client,a.name,a.interval)
    elif a.operation=="status":
        print(json.dumps(level0(c),indent=2))
        async for w in client.list_workflows(query="WorkflowId STARTS_WITH '"+queue(a.name)+"-'"):
            print(w.id,w.run_id,w.status.name)
    elif a.operation=="stop":
        await handle.delete()
    elif a.operation=="pause":
        await handle.pause()
    elif a.operation=="resume":
        await handle.unpause()


if __name__=="__main__":
    asyncio.run(run())
