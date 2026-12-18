"""A VPN handoff with separate processes for the durable-restart experiment."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import uuid

from lab.qwen import credentials,URL,MODEL
from .corpus import FACTS
from .state import Task,OBSERVED


def identify(token):
    import httpx
    headers={"Authorization":"Bearer "+token}
    with httpx.Client(headers=headers,timeout=8,trust_env=False) as c:
        for route in ("/models","/models/"+MODEL):
            try:
                r=c.get(URL+route)
                if r.status_code!=200:
                    continue
                obj=r.json()
                for d in obj.get("data",[obj]):
                    if d.get("id")!=MODEL and route=="/models":
                        continue
                    for k in ("max_model_len","context_length","max_context_length","context_window"):
                        if isinstance(d.get(k),int) and d[k]>0:
                            return d[k]
            except (httpx.HTTPError,ValueError,TypeError,AttributeError):
                continue


def main():
    offline="--fixture" in sys.argv
    tag=("test" if offline else "course")+"-"+uuid.uuid4().hex[:7]
    env=dict(os.environ,LANGSMITH_TRACING="false",LANGCHAIN_TRACING_V2="false")
    actual=None
    if not offline:
        token=credentials()
        actual=identify(token)
        env["QWEN_API_KEY"]=token
    print("Run",tag,"| actual maximum",actual or "unconfirmed","| measured capacity >=",OBSERVED,flush=True)
    if actual and actual<12000:
        raise SystemExit("Server context changed. Review limits before launching.")
    def call(command,task,*options):
        cmd=[sys.executable,"-u","-m","harness.cli",command,task,*options]
        if command!="resume":
            if offline:
                cmd+=["--fixture"]
            if actual:
                cmd+=["--actual-window",str(actual)]
        proc=subprocess.run(cmd,env=env,timeout=1000)
        if proc.returncode:
            print("Child exit",proc.returncode)
        return Task(task)
    def stats(t):
        s=t.s
        evidence=" ".join(d["quote"] for d in s["evidence"].values())
        markers={1:r"\b173\b",121:r"\b41\b",250:r"\b29\b",381:r"\b64\b",
                 510:r"\b(?:two|2)\s+(?:independent\s+)?reviewers\b"}
        return dict(id=t.name,model=s["model"],status=s["status"],reason=s["reason"],
                    usage=t.used,evidence_facts=sum(v in evidence for v in FACTS.values()),
                    answer_markers={str(k):bool(re.search(pattern,s["answer"],re.I))
                                    for k,pattern in markers.items()} if s["kind"]=="local" else {},
                    evidence_count=len(s["evidence"]),actual_window=s['actual_window'])
    report={}
    def update(label,t):
        report[label]=stats(t)
        Path(".lab2",tag+".json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("1/3 Local comparison without compaction",flush=True)
    base=call("local",tag+"-base","--baseline")
    update("baseline",base)
    print("2/3 Local run, pause at four model calls, then restore in another process",flush=True)
    local=call("local",tag+"-local","--limit","steps=4")
    update("before_restart",local)
    if local.s["reason"]=="steps budget":
        local=call("resume",local.name,"--limit","steps=45")
    update("harness",local)
    print("3/3 Topic-based web research",flush=True)
    web=call("web",tag+"-web")
    update("web",web)
    print("Saved",tag+".json","and task folders in .lab2",flush=True)
    # Use the reserved synthesis stage if exploration ran out of search calls
    # or the model ended its turn without a complete, cited overview.
    reasons={"searches budget","Missing or invalid evidence references",
             "Incomplete local evidence","Need five cited pages and two queries"}
    if not offline and any(t.s["status"]=="paused" and t.s["reason"] in reasons
                           for t in (local,web)):
        subprocess.run([sys.executable,"-u","-m","harness.conclude",tag],
                       env=env,timeout=480,check=True)


if __name__=="__main__":
    main()
