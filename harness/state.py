import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from contextlib import contextmanager

from lab.files import Workspace

# 12,077 is a measured lower bound, never claimed as the configured maximum.
OBSERVED = 12077
DEFAULTS = dict(tokens=460000, steps=45, tools=90, searches=5, http=16,
                bytes=4000000, seconds=900, window=12000, output=1152,
                margin=384, preview=1300, aggregate=2600, retries=1,
                model_timeout=90, http_timeout=15, tool_timeout=65, redirects=3,
                page_bytes=450000)


class Stop(Exception):
    """Cooperative stop at a durable boundary."""


def encode(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def sha(x):
    return hashlib.sha256(x.encode()).hexdigest()


def now():
    return time.time()


def validate(limits, actual):
    if set(limits) != set(DEFAULTS) or any(type(n) != int or n < 0 for n in limits.values()):
        raise ValueError("Unknown or invalid limit")
    if actual is not None and (type(actual) != int or actual < 1):
        raise ValueError("Invalid server window")
    if not 0 < limits["window"] <= (actual if actual is not None else OBSERVED):
        raise ValueError("Unsafe working window")
    if min(limits["preview"],limits["aggregate"]) < 160 or not limits["output"]:
        raise ValueError("Tool envelopes and model output need space")


class Task:
    def __init__(self, name, *, create=False, kind="local", goal="", limits=None,
                 actual=None, baseline=False, provider="github"):
        if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", name):
            raise ValueError("Bad task ID")
        self.name = name
        root = Workspace(Path.cwd())
        self.folder = root.path(".lab2/"+name)
        if create:
            validate({**DEFAULTS, **(limits or {})}, actual)
            self.folder.mkdir(parents=True, exist_ok=False)
            (self.folder/"workspace/input").mkdir(parents=True)
            (self.folder/"workspace/data").mkdir()
        self.box = Workspace(self.folder)
        self.ws = Workspace(self.box.path("workspace"))
        path = self.box.path("task.db")
        if not create and not path.exists():
            raise ValueError("Task not found")
        self.db = sqlite3.connect(path, timeout=5)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS signal(id INTEGER PRIMARY KEY, cmd TEXT);
        CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, body TEXT);
        """)
        if create:
            self.s = dict(task_id=name, thread_id=name, root=str(root.root), kind=kind,
                goal=goal, baseline=baseline, provider=provider, actual_window=actual,
                limits={**DEFAULTS, **(limits or {})}, usage=dict(tokens=0,steps=0,tools=0,
                http=0, searches=0, bytes=0, compactions=0, peak=0, elapsed=0, restarts=0),
                status="queued", reason="", queries=[], queue={}, ranges={}, evidence={},
                summary="", cut=0, operations={}, errors=[], answer="", plan="Discover, inspect, compare, cite",
                observations=[], files={}, attempts=0, progress="", open_questions=[])
            self.save()
        else:
            self.reload()
        self.clock = None

    def reload(self):
        self.s = json.loads(self.db.execute("SELECT body FROM state WHERE id=1").fetchone()[0])
        if self.s["root"] != str(Path.cwd().resolve()):
            raise ValueError("Task root changed")

    @property
    def limits(self):
        return self.s["limits"]

    @property
    def used(self):
        return self.s["usage"]

    def save(self, event=None, **data):
        if self.s.get("kind")=="navigation" and event:
            data.setdefault("agent",getattr(self,"role","runner"))
            data.setdefault("thread",getattr(self,"thread",self.name))
        if getattr(self,"clock",None) is not None:
            tick = time.monotonic()
            self.used["elapsed"] += tick - self.clock
            self.clock = tick
        with self.db:
            self.db.execute("REPLACE INTO state VALUES(1,?)", (encode(self.s),))
            if event:
                self.db.execute("INSERT INTO events(body) VALUES(?)",
                                (encode(dict(time=now(),event=event,**data)),))
        if os.getenv("LAB2_PROGRESS")=="1" and event in ("model_start","compact","tool","stop"):
            print(f'  step {self.used["steps"]} | {event} {data.get("name","")} | '
                  f'{len(self.s["evidence"])} evidence | {self.used["compactions"]} compactions',flush=True)

    def signal(self, action):
        if action not in ("pause","cancel"):
            raise ValueError(action)
        with self.db:
            self.db.execute("REPLACE INTO signal VALUES(1,?)",(action,))

    def check(self):
        row = self.db.execute("SELECT cmd FROM signal WHERE id=1").fetchone()
        if row:
            raise Stop(row[0])
        if self.remaining() <= 0:
            raise Stop("deadline")

    def remaining(self):
        return self.limits["seconds"] - self.used["elapsed"] - (
            time.monotonic()-self.clock if self.clock is not None else 0)

    def reserve(self, **cost):
        self.check()
        for k,n in cost.items():
            if n < 0 or self.used[k]+n > self.limits[k]:
                raise Stop(k+" budget")
        for k,n in cost.items():
            self.used[k] += n
        self.save("reserve", cost=cost)

    def artifact(self, text):
        key = sha(text)[:24]
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO artifacts VALUES(?,?)",(key,text))
        return key

    def read_artifact(self, key):
        row = self.db.execute("SELECT body FROM artifacts WHERE id=?",(key,)).fetchone()
        if not row:
            raise ValueError("Unknown artifact")
        return row[0]

    def export(self):
        def write(name, text):
            p = self.box.path(name)
            tmp = self.box.path(name+".tmp")
            tmp.write_text(text,encoding="utf-8")
            tmp.replace(p)
        body = {k:v for k,v in self.s.items() if k not in ("operations","root")}
        body["artifact_count"] = self.db.execute("SELECT count(*) FROM artifacts").fetchone()[0]
        write("status.json",json.dumps(body,indent=2,ensure_ascii=False))
        write("trace.jsonl","".join(x[0]+"\n" for x in self.db.execute("SELECT body FROM events ORDER BY id")))
        s=self.s
        lines = ["# "+s["goal"],"",f'Status — {s["status"]} {s["reason"]}',"",
                 s["answer"] or "Partial research. Evidence collected so far follows.","","## Source evidence"]
        for k,e in s["evidence"].items():
            lines += ["",f'- [{k}] {e["source"]} · {e["location"]}',"  > "+e["quote"]]
        if s["files"]:
            lines += ["","## Local coverage",""]
            for k,v in s["files"].items():
                lines.append(f'- {k} · {v["pages"]} pages · inspected ranges {s["ranges"].get(k,[])}')
        if s["queries"]:
            lines += ["","## Queries and discovered queue",""]
            lines += ["- "+q["query"] for q in s["queries"]]
            for k,q in s["queue"].items():
                lines.append(f'- {k} · {q["status"]} · {q["url"]} · {q["reason"]}')
        lines += ["","## Outstanding questions",""]+["- "+x for x in s["open_questions"]]
        write("overview.md","\n".join(lines)+"\n")

    @contextmanager
    def exclusive(self):
        import sys
        with self.box.path("runner.lock").open("a+b") as lock:
            lock.seek(0)
            if sys.platform=="win32":
                import msvcrt
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.reload()
            yield
