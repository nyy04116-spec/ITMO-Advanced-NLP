import asyncio
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from langgraph.errors import GraphRecursionError

from lab.cli import Conversation
from lab.files import Workspace, digest
from lab.replay import Script, calls
from lab.seed import seed
from lab.tools import bindings, fetch, prompt, validate_url
from lab import qwen


@pytest.fixture
def ws(tmp_path):
    seed(tmp_path / "workspace")
    return Workspace(tmp_path / "workspace")


def test_contracts(ws):
    async def test():
        ts = {t.name:t.ainvoke for t in bindings(ws, {}, None)}
        listing = await ts["ls"]({"path":"input"})
        assert listing["entries"][0]["name"] == "a"
        assert listing["entries"][0]["type"] == "dir"
        assert not (await ts["read"]({"path":"input/gone.txt"}))["ok"]
        for mode, value in [("overwrite","α\nβ\n"),("append","γ")]:
            assert (await ts["write"]({"path":"notes/new.txt","content":value,"mode":mode}))["ok"]
        p = dict(path="notes/new.txt")
        assert (await ts["read"](p))["text"] == "α\nβ\nγ"
        assert (await ts["tail"](dict(**p,n=2)))["text"] == "β\nγ"
        assert (await ts["head"](dict(**p,n=1)))["text"] == "α\n"
        assert (await ts["head"](dict(**p,n=9)))["text"] == "α\nβ\nγ"
        assert (await ts["tail"](dict(path="input/empty.txt",n=2)))["text"] == ""
        for n in (0,-1):
            assert not (await ts["tail"](dict(**p,n=n)))["ok"]
        g = await ts["grep"](dict(pattern="search",path="input",recursive=True,max_matches=1))
        assert g["truncated"] and g["matches"][0]["line"] == 1
        assert not (await ts["grep"](dict(pattern="inverted",path="input",recursive=False)))["matches"]
        assert "1. List input" not in prompt()
        assert "1. List input" in (await ts["load_skill"](dict(name="organize_files")))["skill"]
    asyncio.run(test())


@pytest.mark.parametrize("name",["../outside","input/../../file","C:/root","/tmp/file",
                                  r"\\network\share","input/test:stream","input/.. /test"])
def test_paths(ws, name):
    with pytest.raises(ValueError):
        ws.path(name)


def test_link(ws, tmp_path):
    outside = tmp_path/"other"
    outside.mkdir()
    link = ws.root/"input"/"link"
    if os.name == "nt":
        result = subprocess.run(["cmd.exe","/c","mklink","/J",str(link),str(outside)])
        if result.returncode:
            # Restricted Windows accounts cannot create links. Check an existing
            # OS compatibility junction with path validation only, without I/O.
            junction = Path.home()/"Application Data"
            if not junction.is_junction():
                pytest.skip("No junction available under this account")
            with pytest.raises(ValueError,match="Linked paths"):
                Workspace(junction.parent).path(junction.name + "/bad")
            return
    else:
        link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        ws.write("input/link/bad", "x","overwrite")
    assert not (outside/"bad").exists()


def test_moves(ws):
    a, b, target = "input/a/notes.md","input/b/notes.md","data/search/notes.md"
    original = digest(ws.path(a))
    d = ws.move(a,target)
    assert not ws.path(a).exists()
    with pytest.raises(FileExistsError):
        ws.move(b,target)
    assert ws.path(b).exists() and digest(ws.path(target)) == original
    with pytest.raises(ValueError):
        ws.write(target,"corrupt","overwrite")
    new = ws.move(target,"data/new/notes.md")
    assert new["document_id"] == d["document_id"]
    assert new["content_hash"] == original
    assert ws.move("input/empty.txt","data/review/empty.txt")["indexing_status"] == "empty"


def test_outage_and_retry(ws):
    d = ws.move("input/a/notes.md","data/search/notes.md")
    ident = d["document_id"]
    ws.status(ident, "indexed")
    async def test():
        alive = False
        async def rpc(name, args):
            if not alive:
                raise RuntimeError("offline")
            return {"updated": 2}
        specs = {"sync_document":("repair",dict(type="object",properties={"document_id":{"type":"string"}}))}
        ts = {t.name:t.ainvoke for t in bindings(ws,specs,rpc)}
        r = await ts["move"](dict(source=d["current_path"],destination="data/new/notes.md"))
        assert r["sync_error"] == "offline"
        assert ws.documents()[ident]["indexing_status"] == "pending_sync"
        alive = True
        assert (await ts["sync_document"](dict(document_id=ident)))["ok"]
        assert ws.documents()[ident]["indexing_status"] == "indexed"
    asyncio.run(test())


def test_loop_guard(ws,tmp_path):
    model = Script(responses=[calls("ls",dict(path="input")) for _ in range(6)])
    c = Conversation(model,bindings(ws,{},None),tmp_path/"loop.jsonl","loop-fixture",limit=4)
    with pytest.raises(GraphRecursionError):
        asyncio.run(c.turn("loop"))
    assert not c.history
    assert "GraphRecursionError" in c.trace.read_text()
    print(c.trace.read_text(encoding="utf-8"))


def test_unavailable_mcp(ws, tmp_path):
    from langchain_core.messages import AIMessage
    doc = ws.move("input/brief.txt","data/search/brief.txt")
    ident = doc["document_id"]
    async def offline(name, args):
        raise RuntimeError("MCP unavailable (injected test outage)")
    schema = {"type":"object","properties":{
        "document_id":{"type":"string"},"start_line":{"type":"integer"},"end_line":{"type":"integer"}}}
    specs = {"upsert_excerpts":("Index selected source lines", schema)}
    model = Script(responses=[
        calls("upsert_excerpts",dict(document_id=ident,start_line=1,end_line=2)),
        calls("move",dict(source="input/reading.md",destination="data/search/reading.md")),
        AIMessage(content="Indexing failed. The next file moved successfully.")])
    c = Conversation(model,bindings(ws,specs,offline),tmp_path/"offline.jsonl","outage-fixture")
    asyncio.run(c.turn("Index brief.txt, then organize reading.md even if indexing fails."))
    assert ws.documents()[ident]["indexing_status"] == "error"
    assert ws.path("data/search/reading.md").is_file()
    assert "MCP unavailable" in c.trace.read_text(encoding="utf-8")
    print(c.trace.read_text(encoding="utf-8"))


def test_http():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow":
                time.sleep(.35)
                return
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location","/ok")
                self.end_headers()
                return
            self.send_response(404 if self.path == "/err" else 200)
            self.send_header("Content-Type","text/plain")
            self.end_headers()
            self.wfile.write(b"hello"*4096)

    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with pytest.raises(ValueError):
            validate_url(httpx.URL(url))
        local = lambda p: fetch(url+p,timeout=.2,validate=lambda _: None)
        r = local("/redirect")
        assert r["final_url"].endswith("/ok") and r["status"] == 200
        assert r["truncated"] and len(r["text"]) == 16384
        with pytest.raises(httpx.HTTPStatusError):
            local("/err")
        with pytest.raises(httpx.TimeoutException):
            local("/slow")
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("status", [200,401])
def test_vpn_diagnostic(monkeypatch,status):
    def handle(request):
        assert request.headers["authorization"] == "Bearer dummy-test-only"
        if status == 401:
            return httpx.Response(401,text="dummy-test-only")
        if request.method == "GET":
            return httpx.Response(200,json={"data":[{"id":qwen.MODEL,"max_model_len":8192}]})
        payload = json.loads(request.content)
        result = {"content":"OK"}
        if payload.get("tools"):
            if len(payload["messages"]) == 1:
                result = {"tool_calls":[{"id":"a","type":"function","function":{
                    "name":"lookup","arguments":json.dumps({"key":"itmo"})}}]}
            else:
                result = {"content":payload["messages"][-1]["content"]}
        return httpx.Response(200,json={"choices":[{"message":result}]})
    cls = httpx.Client
    monkeypatch.setattr(qwen,"URL","https://fixture.invalid/v1")
    monkeypatch.setenv("QWEN_API_KEY","dummy-test-only")
    monkeypatch.setattr(httpx,"Client",lambda **kw:cls(transport=httpx.MockTransport(handle),**kw))
    result = qwen.check()
    assert "dummy-test-only" not in json.dumps(result)
    assert result["tool_roundtrip"] is (status == 200)
    assert result["chat_status"] == status
