"""Run from the repository root with python -m harness.cli."""
import argparse
import asyncio
import json
import os
import sys

import httpx
from langchain_openai import ChatOpenAI
from .agent import execute
from .corpus import LOCAL, WEB, seed
from .state import Task, validate
from lab.qwen import MODEL, URL, credentials


def parameters(args):
    out={}
    for pair in args:
        key,n=pair.split("=",1)
        out[key]=int(n)
    return out


async def fixture_page(request):
    n=int(request.url.path[1:])+1
    return httpx.Response(200,text=f"Fixture fact for project {n}\n"+("large response\n"*300)+f"Tail marker {n}")


async def run(t):
    if t.s["model"]=="fixture":
        from .fixture_model import Fixture
        model=Fixture(responses=[],mode=t.s["kind"])
        transport=httpx.MockTransport(fixture_page)
    else:
        if MODEL!=t.s["model"]:
            raise ValueError("Cannot change models during a task")
        token=credentials()
        os.environ.pop("QWEN_API_KEY",None)
        model=ChatOpenAI(api_key=token,base_url=URL,model=MODEL,temperature=0,
                        max_tokens=t.limits["output"],max_retries=0,
                        http_client=httpx.Client(trust_env=False,timeout=t.limits["model_timeout"]),
                        http_async_client=httpx.AsyncClient(trust_env=False,timeout=t.limits["model_timeout"]),
                        use_responses_api=False)
        transport=None
    os.environ["ES_INDEX"]="itmo-harness-"+t.name.replace("_","-")
    await execute(t,model,transport)


def info(t):
    s=t.s
    print(json.dumps(dict(task=t.name,status=s["status"],reason=s["reason"],model=s.get("model"),
                          usage=t.used,artifacts=str(t.folder.relative_to(t.folder.parents[1])),
                          evidence=len(s["evidence"]),discovered=len(s["queue"])),ensure_ascii=False))


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("action",choices=["local","web","status","pause","cancel","resume","artifact"])
    cli.add_argument("task_id")
    cli.add_argument("--limit",action="append",default=[],metavar="KEY=INTEGER")
    cli.add_argument("--actual-window",type=int)
    cli.add_argument("--fixture",action="store_true")
    cli.add_argument("--baseline",action="store_true")
    cli.add_argument("--goal")
    cli.add_argument("--artifact-id")
    args=cli.parse_args()
    create=args.action in ("local","web")
    limits=parameters(args.limit)
    if create:
        t=Task(args.task_id,create=True,kind=args.action,
               goal=args.goal or (WEB if args.action=="web" else LOCAL),
               baseline=args.baseline,provider="fixture" if args.fixture else "github",
               actual=args.actual_window,limits=limits)
        t.s["model"]="fixture" if args.fixture else MODEL
        if args.action=="local":
            seed(t)
        t.save("created",model=t.s["model"],limits=t.limits)
    else:
        t=Task(args.task_id)
        if args.action=="status":
            info(t)
            return
        if args.action=="artifact":
            print(t.read_artifact(args.artifact_id))
            return
        if args.action in ("pause","cancel"):
            if t.s["status"] not in ("cancelled","completed"):
                t.signal(args.action)
                try:
                    with t.exclusive():
                        t.s.update(status="paused" if args.action=="pause" else "cancelled",reason=args.action)
                        t.save("control",action=args.action)
                        t.export()
                except OSError:
                    print("Signal recorded. In-flight calls have bounded timeouts.")
            info(t)
            return
        with t.exclusive():
            if t.s["status"] in ("cancelled","completed"):
                info(t)
                return
            if any(k not in t.limits or n<t.limits[k] for k,n in limits.items()):
                raise ValueError("Resume only permits explicit increases")
            new={**t.limits,**limits}
            actual=args.actual_window or t.s["actual_window"]
            validate(new,actual)
            t.s.update(limits=new,actual_window=actual)
            t.db.execute("DELETE FROM signal")
            t.save("resume_requested",limits=new,prior_usage=t.used)
    print("Task",t.name,"| mode",t.s["model"],"| cost and progress saved under .lab2",flush=True)
    try:
        asyncio.run(run(t))
    finally:
        info(t)


if __name__=="__main__":
    main()
