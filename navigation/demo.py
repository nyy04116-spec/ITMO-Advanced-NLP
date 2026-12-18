"""Windows end-to-end launcher. No credentials on the command line or in evidence."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from lab.local_node import local_node
from lab.qwen import credentials
from .embedding import weights


def run():
    p=argparse.ArgumentParser()
    p.add_argument("--fixture",action="store_true")
    p.add_argument("--name")
    a=p.parse_args()
    name=a.name or ("practice" if a.fixture else "course")
    import re
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,42}",name):
        raise ValueError("Invalid corpus name")
    root=Path(".lab2")
    root.mkdir(exist_ok=True)
    folder=root/("nav-"+name)
    def status():
        path=folder/"status.json"
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    if (folder/"checks.json").is_file() and status().get("status")=="ready":
        print("This demo already finished. See",folder)
        return 0
    weights()
    token=None if a.fixture else credentials()
    os.environ.pop("QWEN_API_KEY",None)
    with local_node(root):
        def stage(*args,planned=""):
            command,*rest=args
            env=dict(os.environ)
            cmd=[sys.executable,"-u","-m","navigation.cli",command,name,*rest]
            if a.fixture:
                cmd.append("--fixture")
            else:
                env["QWEN_API_KEY"]=token
            with (root/(name+"-process.log")).open("ab") as log:
                result=subprocess.run(cmd,env=env,stderr=log)
            s=status()
            if result.returncode==3 and planned and s.get("reason")==planned:
                print("Expected pause. Continuing in a new process.",flush=True)
            elif result.returncode!=0:
                print("Stopped at",command,s.get("reason",""),"in",folder)
                raise SystemExit(result.returncode)
            return s
        first="fixtures/lab3/initial"
        later="fixtures/lab3/later"
        s=status()
        if not s or not any(v.get("status")=="done" for v in s.get("imports",{}).values()):
            s=stage("ingest",first,"--batch-budget","1",planned="import batch budget")
        if not s.get("controls"):
            stage("ingest",first)
            stage("ingest",later)
            before=(folder/"workspace"/"manifest.json").read_bytes()
            stage("ingest",later)
            if before!=(folder/"workspace"/"manifest.json").read_bytes():
                raise RuntimeError("Manifest changed on repeat")
        s=stage("verify",planned="planned partial traversal")
        if s["status"]=="paused":
            stage("verify")
        if not (folder/"checks.json").is_file():
            raise RuntimeError("Incomplete demo")
        print("Saved checks, history, coverage and trace in",folder)
    return 0


if __name__=="__main__":
    try:
        raise SystemExit(run())
    except Exception as e:
        print("Launch stopped:",type(e).__name__,". Inspect .lab2 locally.")
        raise SystemExit(1)
