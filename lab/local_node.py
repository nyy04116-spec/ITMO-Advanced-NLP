"""Start the lab's Windows-only loopback node when needed."""
from contextlib import contextmanager
import os
import subprocess
import time

import httpx


def ready():
    try:
        with httpx.Client(trust_env=False, timeout=2) as client:
            r = client.get(os.environ["ES_URL"] + "/_cluster/health")
            return (r.headers.get("x-elastic-product") == "Elasticsearch"
                    and r.is_success and r.json()["status"] in ("green", "yellow"))
    except httpx.HTTPError:
        return False


@contextmanager
def local_node(out):
    os.environ["ES_URL"] = "http://127.0.0.1:19200"
    if ready():
        yield
        return

    import win32api
    import win32job
    import win32con

    job = win32job.CreateJobObject(None, "lab1-" + out.name + "-" + str(os.getpid()))
    key = win32job.JobObjectExtendedLimitInformation
    settings = win32job.QueryInformationJobObject(job, key)
    settings["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, key, settings)
    print("Starting local Elasticsearch. Please wait...", flush=True)
    env = dict(os.environ)
    env.pop("QWEN_API_KEY", None)
    with (out / "elastic.log").open("wb") as log:
        p = subprocess.Popen(["cmd.exe", "/d", "/c", "start-elastic.cmd"], env=env,
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE,
                                          False, p.pid)
            try:
                win32job.AssignProcessToJobObject(job, handle)
            finally:
                handle.Close()
            end = time.monotonic() + 120
            while not ready():
                if p.poll() is not None or time.monotonic() > end:
                    raise RuntimeError("Local Elasticsearch failed to start")
                time.sleep(1)
            yield
        finally:
            # Scope cleanup to this launcher's process tree. Never stop a pre-existing node.
            job.Close()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.terminate()
