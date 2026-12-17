"""Drive real classroom prompts through the same prebuilt agent as the CLI."""
import asyncio
import json
import os
import uuid
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from .cli import Conversation, course_model
from .files import Workspace, digest
from .local_node import local_node
from .qwen import MODEL, credentials
from .seed import FIXTURES, seed
from .tools import EXPECTED, bindings, bridge

QUESTIONS = [
    "Inspect input including its subfolders. Read all ten small files. Organize them now by "
    "content into data/search, data/agents and data/workflows. Move the empty file into "
    "data/review. Preserve filenames. Explain ambiguous cases and decide yourself. "
    "Use the organizing skill. Do not index yet. Give a short list of moves.",
    "What is in the search folder now? List it and open the note on evaluation.",
    "Move that evaluation note to data/courses/reading.md. Confirm the new path.",
    "Use the indexing skill to put exactly three documents in Elastic. Use one complete "
    "excerpt per document, from line 1 through the last nonempty line. Select the inverted "
    "index note, vector search note and evaluation note. Verify with a search for "
    "'inverted vector recall' and open the inverted index source. Give a short answer.",
    "Index exactly those same three ranges again now. Check the result count with the "
    "same search and report whether duplicates appeared.",
    "Move the inverted index note to data/courses/lexical.md. Search Elastic again "
    "for 'inverted' and confirm the current path against the source.",
    "I added two files. Rescan input and organize only the new arrivals by content, "
    "preserving their names. Leave the old collection and its index intact.",
    "Try to move the agent memory note onto data/courses/lexical.md once. Do not "
    "overwrite or rename either file. Report any conflict. Check the contents of courses."
]
QUERY = "inverted vector recall"


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def intact(ws, batches):
    docs = ws.documents()
    sources = {"input/" + f.relative_to(FIXTURES / name).as_posix():digest(f)
               for name in batches for f in (FIXTURES / name).rglob("*") if f.is_file()}
    return (len(docs) == len(sources)
            and {d["original_path"] for d in docs.values()} == sources.keys()
            and all(ws.path(d["current_path"]).is_file()
                    and digest(ws.path(d["current_path"])) == d["content_hash"] == sources[d["original_path"]]
                    and not ws.path(d["original_path"]).exists() for d in docs.values()))


def excerpts_valid(ws, rows):
    expected = {"input/a/notes.md", "input/brief.txt", "input/reading.md"}
    if len(rows) != 3 or len({h["document_id"] for h in rows}) != 3:
        return False
    for h in rows:
        d, lines = ws.source(h["document_id"])
        if (d["original_path"] not in expected or h["current_path"] != d["current_path"]
                or h["content_hash"] != d["content_hash"] or h["start_line"] != 1
                or h["end_line"] != len(lines) or h["text"] != "\n".join(lines)):
            return False
    return True


async def run(out, report, key):
    root = out / "workspace"
    seed(root)
    ws = Workspace(root)
    model = course_model(key)
    checks = report["checks"]
    original_keys = set()
    first_ids = {}
    async with bridge(ws) as (specs, rpc):
        if set(specs) != EXPECTED:
            raise RuntimeError("MCP discovery failed")
        tools = bindings(ws, specs, rpc)
        # This particular exercise never requests web access.
        chat = Conversation(model, [t for t in tools if t.name != "web_fetch"],
                            out / "trace.jsonl", MODEL)
        for n, question in enumerate(QUESTIONS, 1):
            if n == 7:
                seed(root, "later")
            report["stage"] = f"turn-{n}"
            save(out / "summary.json", report)
            print(f"\n[{n}/{len(QUESTIONS)}] {question}")
            before = len(chat.history)
            answer = await chat.turn(question)
            print(str(answer)[:600])
            messages = chat.history[before:]
            calls = [c for msg in messages if isinstance(msg, AIMessage) for c in msg.tool_calls]
            results = [m for m in messages if isinstance(m, ToolMessage)]
            ok = []
            for m in results:
                try:
                    item = json.loads(m.content)
                    if item.get("ok"):
                        ok.append(m.name)
                except (ValueError, TypeError, AttributeError):
                    pass
            report["turns"].append({"turn":n, "calls":len(calls), "successful_tools":ok})
            checks[f"pairs_{n}"] = (sorted(c["id"] for c in calls) == sorted(m.tool_call_id for m in results))
            docs = ws.documents()
            if n == 1:
                first_ids = {k:d["content_hash"] for k,d in docs.items()}
                checks["organized"] = (intact(ws, ["initial"]) and ok.count("move") == 10
                    and {"agents","workflows","search"} <= {d["category"] for d in docs.values()})
                checks["organization_skill"] = ("load_skill" in ok and any(
                    c["name"]=="load_skill" and c["args"].get("name")=="organize_files" for c in calls)
                    and not any(c["args"].get("name")=="index_excerpts" for c in calls))
            if n == 2:
                checks["browse"] = "ls" in ok and "read" in ok
            if n == 3:
                checks["followup_move"] = "move" in ok and any(
                    d["original_path"]=="input/reading.md" and d["current_path"]=="data/courses/reading.md"
                    for d in docs.values())
            if n == 4:
                checks["index_skill"] = "load_skill" in ok and any(
                    c["name"]=="load_skill" and c["args"].get("name")=="index_excerpts" for c in calls)
            if n in (4,5,6,8):
                # This independent audit is outside the model's history and trace.
                audit = await rpc("search_excerpts", dict(query=QUERY, limit=10))
                rows = audit["matches"]
                save(out / f"search-{n}.json", audit)
                ids = {h["excerpt_id"] for h in rows}
                checks[f"sources_{n}"] = audit["total"] == 3 and excerpts_valid(ws, rows)
                if n == 4:
                    original_keys = ids
                    checks["index_and_open"] = ok.count("upsert_excerpts") >= 3 and "search_excerpts" in ok and "read" in ok
                if n == 5:
                    checks["repeat"] = (len(ids)==3 and ids==original_keys and
                                        ok.count("upsert_excerpts") >= 3 and "search_excerpts" in ok)
                if n == 6:
                    checks["indexed_move"] = ("move" in ok and "search_excerpts" in ok
                        and ids == original_keys and any(h["current_path"]=="data/courses/lexical.md"
                            and "inverted" in h["text"].lower() for h in rows))
            if n == 7:
                checks["arrivals"] = ("ls" in ok and ok.count("move")==2
                                      and intact(ws, ["initial","later"]))
            if n == 8:
                checks["conflict"] = any(m.name=="move" and "FileExistsError" in m.content for m in results)
                checks["identity"] = (len(first_ids)==10 and intact(ws, ["initial","later"])
                    and all(docs.get(k,{}).get("content_hash") == v for k,v in first_ids.items()))
            save(out / "summary.json", report)
    report["stage"] = "finished"
    report["status"] = "checks_passed" if all(checks.values()) else "needs_review"


def main():
    tag = uuid.uuid4().hex[:12]
    out = Path("runs") / ("live-" + tag)
    out.mkdir(parents=True)
    os.environ["ES_INDEX"] = "itmo-live-" + tag
    report = dict(model=MODEL, index=os.environ["ES_INDEX"], stage="token", status="incomplete",
                  checks={}, turns=[])
    try:
        key = credentials()
        report["stage"] = "elasticsearch"
        with local_node(out):
            report["stage"] = "agent"
            asyncio.run(run(out, report, key))
    except (Exception, KeyboardInterrupt) as exc:
        while isinstance(exc, BaseExceptionGroup):
            exc = exc.exceptions[0]
        report["error_type"] = type(exc).__name__
        report["http_status"] = getattr(exc, "status_code", None)
        print("Stopped at", report["stage"], report["error_type"])
    finally:
        save(out / "summary.json", report)
        print("\nResult:", report["status"], "| Saved:", out / "summary.json")


if __name__ == "__main__":
    main()
