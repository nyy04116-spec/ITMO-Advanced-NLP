"""One CLI for importing folders, asking questions and persistent chat."""
import argparse
import asyncio
import json
import os
from pathlib import Path
from harness.state import Stop
from .runtime import session,task,live_model,LIMITS
from .ingest import ingest


async def execute(a):
    existing=Path(".lab2","nav-"+a.corpus,"task.db").exists()
    t=task(a.corpus,create=a.command=="ingest" and not existing)
    if a.fixture:
        from .fixture import Offline
        model=Offline(responses=[])
    else:
        model=live_model()
        os.environ.pop("QWEN_API_KEY",None)
    if existing and t.s["attempts"] and t.s["provider"]!=getattr(model,"model_name","fixture"):
        raise ValueError("Choose a separate corpus for this provider")
    limits={k:getattr(a,k) for k in ("steps","tokens","tools","seconds","bytes") if getattr(a,k)!=None}
    async with session(t,model,limits) as rt:
        if a.command=="ingest":
            print(await ingest(rt,a.input,a.batch_budget))
        else:
            from .agents import ask
            if a.command=="ask":
                print(await ask(rt,a.input))
            elif a.command=="chat":
                while True:
                    q=input("You> ").strip()
                    if q in ("exit","quit","/exit"):
                        break
                    if q:
                        print(await ask(rt,q))
            else:
                from .verify import scenarios
                await scenarios(rt)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["ingest","ask","chat","verify"])
    p.add_argument("corpus")
    p.add_argument("input",nargs="?")
    p.add_argument("--fixture",action="store_true",help="Offline integration tests only")
    p.add_argument("--batch-budget",type=int)
    for key in ("steps","tokens","tools","seconds","bytes"):
        p.add_argument("--"+key,type=int)
    a=p.parse_args()
    if a.command in ("ingest","ask") and not a.input:
        p.error("Supply the folder or question")
    try:
        asyncio.run(execute(a))
    except Stop as err:
        print("Paused:",err,flush=True)
        return 3
    except Exception as err:
        if a.fixture:
            raise
        print("Stopped:",type(err).__name__,". See status.json and trace.jsonl.")
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
