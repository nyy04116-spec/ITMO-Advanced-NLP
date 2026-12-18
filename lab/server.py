"""A separate stdio MCP server. Only this process talks to Elasticsearch."""
import hashlib
import os
import re
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from .files import Workspace

load_dotenv()
ws = Workspace(os.environ["LAB_ROOT"])
index = os.getenv("ES_INDEX", "itmo-lab1-excerpts")
if not re.fullmatch(r"itmo-[a-z0-9-]+", index):
    raise ValueError("Use a dedicated itmo- index")
client = httpx.Client(base_url=os.getenv("ES_URL", "http://127.0.0.1:19200"),
                      timeout=6, trust_env=False)
mcp = FastMCP("course-excerpts")


def request(method, suffix="", **kwargs):
    r = client.request(method, "/" + index + suffix, **kwargs)
    r.raise_for_status()
    return r.json()


def prepare():
    if client.head("/" + index).status_code == 404:
        props = {k: {"type": "keyword"} for k in
                 ("excerpt_id", "document_id", "current_path", "category", "content_hash")}
        props.update(text={"type":"text"}, title={"type":"text"}, start_line={"type":"integer"},
                     end_line={"type":"integer"}, indexed_at={"type":"date"})
        request("PUT", json={"settings":{"number_of_replicas":0}, "mappings":{"properties":props}})


@mcp.tool()
def upsert_excerpts(document_id: str, start_line: int, end_line: int) -> dict:
    """Save exact source lines (1-based inclusive) from a catalog document. Repeat for more ranges."""
    d, lines = ws.source(document_id)
    if not 1 <= start_line <= end_line <= len(lines):
        raise ValueError("Bad source range")
    text = "\n".join(lines[start_line - 1:end_line])
    if len(text.encode("utf-8")) > 20480:
        raise ValueError("Choose an excerpt up to 20 KiB")
    if not text.strip():
        raise ValueError("Empty excerpt")
    key = f"{document_id}:{d['content_hash']}:{start_line}:{end_line}"
    ident = hashlib.sha256(key.encode()).hexdigest()
    row = {k:d[k] for k in ("document_id", "title", "current_path", "category", "content_hash")}
    row.update(excerpt_id=ident, start_line=start_line, end_line=end_line, text=text,
               indexed_at=datetime.now(timezone.utc).isoformat())
    prepare()
    result = request("PUT", "/_doc/" + ident, params={"refresh":"true"}, json=row)
    return dict(result=result["result"], excerpt_id=ident, current_path=d["current_path"])


@mcp.tool()
def search_excerpts(query: str, limit: int = 5) -> dict:
    """Search the teaching index lexically. Return exact evidence, paths and line numbers."""
    if not query.strip() or not 1 <= limit <= 10:
        raise ValueError("Provide a query and limit 1..10")
    prepare()
    hits = request("POST", "/_search", json={"size":limit, "query":{"match":{"text":query}}})["hits"]
    rows = []
    for hit in hits["hits"]:
        row = hit["_source"]
        doc, lines = ws.source(row["document_id"])
        if (doc["current_path"] != row["current_path"] or doc["content_hash"] != row["content_hash"]
                or row["text"] != "\n".join(lines[row["start_line"]-1:row["end_line"]])):
            raise ValueError("Stale result, repair synchronization")
        row["truncated"] = len(row["text"]) > 1500
        row["text"] = row["text"][:1500]
        rows.append(row)
    return dict(matches=rows, total=hits["total"]["value"])


@mcp.tool()
def sync_document(document_id: str) -> dict:
    """Repair all indexed paths and categories after a move."""
    d, _ = ws.source(document_id)
    body = {"query":{"term":{"document_id":document_id}}, "script":{
        "source":"ctx._source.current_path=params.p; ctx._source.category=params.c",
        "params":{"p":d["current_path"], "c":d["category"]}}}
    r = request("POST", "/_update_by_query", params={"refresh":"true"}, json=body)
    if r["failures"] or r["timed_out"] or not r["updated"]:
        raise ValueError("Incomplete sync")
    return dict(updated=r["updated"], current_path=d["current_path"])


if __name__ == "__main__":
    mcp.run(transport="stdio")
