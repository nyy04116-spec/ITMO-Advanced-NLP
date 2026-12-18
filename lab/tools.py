"""LangChain tool bindings and MCP session management."""
import asyncio
import inspect
import ipaddress
import json
import os
import socket
import sys
from contextlib import asynccontextmanager, AsyncExitStack
from functools import wraps
from html import unescape
from pathlib import Path
from typing import Literal

import httpx
from langchain_core.tools import StructuredTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent / "skills"
NAMES = ("organize_files", "index_excerpts")
EXPECTED = {"upsert_excerpts", "sync_document", "search_excerpts"}


def prompt():
    text = (HERE / "system.txt").read_text(encoding="utf-8")
    for name in NAMES:
        with (SKILLS / name / "SKILL.md").open(encoding="utf-8") as f:
            next(f)
            text += next(f) + next(f)
    return text


def validate_url(url):
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise ValueError("Supply a public HTTP(S) URL")
    for info in socket.getaddrinfo(url.host, url.port or 443):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("Private destinations disabled")


def fetch(url, timeout=5, validate=validate_url):
    import re
    current = httpx.URL(url)
    with httpx.Client(timeout=timeout, trust_env=False) as c:
        for _ in range(4):
            validate(current)
            with c.stream("GET", current, headers={"Accept-Encoding":"identity"}) as r:
                if r.is_redirect:
                    current = current.join(r.headers["location"])
                    continue
                r.raise_for_status()
                if not r.headers.get("content-type", "").lower().startswith("text/"):
                    raise ValueError("Expected text or HTML")
                raw = bytearray()
                for part in r.iter_bytes(4096):
                    raw.extend(part)
                    if len(raw) > 16384:
                        break
                text = raw[:16384].decode(r.encoding or "utf-8", errors="replace")
                if "html" in r.headers["content-type"]:
                    text = unescape(re.sub("<[^>]*>", " ", text))
                return dict(url=url, final_url=str(current), status=r.status_code,
                            text=text, truncated=len(raw) > 16384)
    raise ValueError("Too many redirects")


@asynccontextmanager
async def bridge(ws, *, module="lab.server", expected=None):
    # Keep the Qwen key out of the child process.
    env = {k:os.environ[k] for k in ("ES_URL", "ES_INDEX", "TMP", "TEMP", "PYTHONUTF8")
           if k in os.environ}
    env["LAB_ROOT"] = str(ws.root)
    names=expected if expected is not None else EXPECTED
    if "LAB3_MODEL_DIR" in os.environ:
        env["LAB3_MODEL_DIR"]=os.environ["LAB3_MODEL_DIR"]
    params = StdioServerParameters(command=sys.executable, args=["-m",module], env=env)
    async with AsyncExitStack() as stack:
        try:
            streams = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(*streams))
            await asyncio.wait_for(session.initialize(), 25)
            listing = await asyncio.wait_for(session.list_tools(), 10)
            specs = {x.name:(x.description, x.inputSchema) for x in listing.tools if x.name in names}
            if set(specs) != names:
                raise ValueError("Server missing tools")
        except Exception as e:
            print("MCP unavailable:", type(e).__name__, file=sys.stderr)
            session, specs = None, {}

        async def rpc(name, args):
            if not session:
                raise RuntimeError("MCP unavailable")
            result = await asyncio.wait_for(session.call_tool(name, args), 60 if expected else 20)
            if result.isError:
                raise RuntimeError(result.content[0].text[:350])
            return result.structuredContent or json.loads(result.content[0].text)
        yield specs, rpc


def bindings(ws, specs, rpc):
    tools = []
    lock = asyncio.Lock()

    def add(fn):
        @wraps(fn)
        async def protected(**kw):
            try:
                async with lock:
                    if inspect.iscoroutinefunction(fn):
                        result = await fn(**kw)
                    else:
                        result = fn(**kw)
                return {"ok": True, **result}
            except Exception as e:
                return {"ok":False, "error":type(e).__name__, "message":str(e)[:400]}
        tools.append(StructuredTool.from_function(coroutine=protected,
            handle_validation_error="Invalid arguments. Check the tool schema."))

    def lines(path, n, reverse):
        if n <= 0:
            raise ValueError("n must be positive")
        parts = ws.read(path).splitlines(keepends=True)
        text = "".join(parts[-n:] if reverse else parts[:n])
        return dict(path=path, text=text[-16000:] if reverse else text[:16000],
                    truncated=len(text) > 16000)

    @add
    def read(path: str):
        """Read one UTF-8 file from the workspace."""
        return lines(path, 2**31, False)

    @add
    def head(path: str, n: int):
        """First n lines in order."""
        return lines(path, n, False)

    @add
    def tail(path: str, n: int):
        """Last n lines in order."""
        return lines(path, n, True)

    @add
    def ls(path: str):
        """List one directory level. Use . for workspace."""
        return ws.listing(path)

    @add
    def grep(pattern: str, path: str, recursive: bool = True, max_matches: int = 10):
        """Literal substring search. Line numbers start at 1."""
        return ws.grep(pattern, path, recursive, max_matches)

    @add
    def write(path: str, content: str, mode: Literal["append","overwrite"]):
        """Write a new note or folder description. Catalog updates are automatic."""
        return ws.write(path, content, mode)

    @add
    async def move(source: str, destination: str):
        """Relocate one file to data/topic/name. Preserve ID and synchronize existing excerpts."""
        result = ws.move(source, destination)
        if result["indexing_status"] == "pending_sync":
            ident = result["document_id"]
            try:
                await rpc("sync_document", {"document_id":ident})
                ws.status(ident, "indexed")
                result["indexing_status"] = "indexed"
            except Exception as e:
                result["sync_error"] = str(e)[:300]
        return result

    @add
    async def web_fetch(url: str):
        """Fetch a user-supplied public text/HTML URL, up to 16 KiB."""
        return await asyncio.wait_for(asyncio.to_thread(fetch, url), 15)

    @add
    def load_skill(name: Literal["organize_files","index_excerpts"]):
        """Read one trusted procedure by name."""
        return dict(skill=(SKILLS / name / "SKILL.md").read_text(encoding="utf-8"))

    def remote(name):
        async def invoke(**args):
            async with lock:
                ident = args.get("document_id")
                doc = ws.documents().get(ident)
                try:
                    row = await rpc(name, args)
                    if doc and name in ("sync_document","upsert_excerpts"):
                        if name == "upsert_excerpts" and doc["indexing_status"] == "pending_sync":
                            await rpc("sync_document", {"document_id":ident})
                        ws.status(ident, "indexed")
                    return dict(ok=True, **row)
                except Exception as e:
                    if doc and doc["indexing_status"] == "unindexed" and name == "upsert_excerpts":
                        ws.status(ident, "error")
                    return dict(ok=False, error=type(e).__name__, message=str(e)[:400])
        return invoke

    for name, (desc, schema) in specs.items():
        tools.append(StructuredTool(name=name, description=desc, args_schema=schema,
                                    coroutine=remote(name)))
    return tools
