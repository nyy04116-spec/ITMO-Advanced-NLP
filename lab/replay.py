"""A fixed model fixture driving real tools, graph, MCP and Elasticsearch. No Qwen."""
import asyncio
import json
import os
import uuid
from pathlib import Path

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

from .cli import Conversation
from .files import Workspace, digest
from .seed import seed, FIXTURES
from .tools import bridge, bindings, EXPECTED


class Script(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def calls(name, *args):
    return AIMessage(content="", tool_calls=[dict(name=name, args=a, id=uuid.uuid4().hex) for a in args])


async def replay():
    tag = uuid.uuid4().hex[:12]
    os.environ["ES_INDEX"] = "itmo-replay-" + tag
    out = Path("runs") / tag
    root = out / "workspace"
    seed(root)
    ws = Workspace(root)
    model = Script(responses=[])
    async with bridge(ws) as (specs, rpc):
        assert set(specs) == EXPECTED
        chat = Conversation(model, bindings(ws, specs, rpc), out / "trace.jsonl", "scripted-fixture")

        async def turn(text, *steps, answer, failures=0):
            model.i = 0
            model.responses = [*steps, AIMessage(content=answer)]
            before = len(chat.history)
            await chat.turn(text)
            messages = chat.history[before:]
            expected = [t["id"] for m in steps for t in m.tool_calls]
            results = [m for m in messages if isinstance(m, ToolMessage)]
            assert sorted(expected) == sorted(m.tool_call_id for m in results)
            values = [json.loads(m.content) for m in results]
            assert sum(not v["ok"] for v in values) == failures, values
            print(text, len(results), "tool results")
            return values

        def organize(mapping):
            return [calls("read", *[dict(path="input/"+p) for p in mapping]),
                    calls("move", *[dict(source="input/"+p, destination="data/"+dest)
                                    for p,dest in mapping.items()])]

        mapping = {"a/notes.md":"search/notes.md","b/notes.md":"agents/notes.md",
                   "brief.txt":"search/brief.txt","reading.md":"search/reading.md",
                   "plan.txt":"agents/plan.txt","log.txt":"agents/log.txt",
                   "handout.md":"workflows/handout.md","meeting.txt":"workflows/meeting.txt",
                   "mixed.md":"workflows/mixed.md","empty.txt":"review/empty.txt"}
        await turn("Inspect and organize input by topic.",
                   calls("load_skill",dict(name="organize_files")),
                   calls("ls",*[dict(path=p) for p in ("input","input/a","input/b")]),
                   *organize(mapping), answer="Ten files moved. Scheduling and recovery put mixed.md in workflows. Empty file in review.")
        assert len(ws.documents()) == 10
        await turn("What's in search?", calls("ls",dict(path="data/search")),
                   answer="brief.txt, notes.md and reading.md.")
        await turn("Move the reading note to courses.",
                   calls("move",dict(source="data/search/reading.md",destination="data/courses/reading.md")),
                   answer="Moved reading.md to courses.")
        chosen = [d["document_id"] for d in ws.documents().values()
                  if d["current_path"] in ("data/search/notes.md","data/search/brief.txt","data/courses/reading.md")]
        assert len(chosen) == 3

        def upserts():
            return calls("upsert_excerpts",*[dict(document_id=i,start_line=1,end_line=len(ws.source(i)[1]))
                                            for i in chosen])

        query = lambda: calls("search_excerpts",dict(query="inverted vector recall"))
        rows = await turn("Index the search and courses documents. Check the results.",
                          calls("load_skill",dict(name="index_excerpts")), upserts(), query(),
                          answer="Stored three excerpts and found all three.")
        assert rows[-1]["total"] == 3
        rows = await turn("Repeat and open the inverted index source.", upserts(), query(),
                          calls("read",dict(path="data/search/notes.md")), answer="The inverted index maps terms to documents.")
        assert rows[-2]["total"] == 3
        ident = next(d["document_id"] for d in ws.documents().values() if d["current_path"]=="data/search/notes.md")
        rows = await turn("Now move that source to courses and search again.",
                          calls("move",dict(source="data/search/notes.md", destination="data/courses/notes.md")),
                          query(), answer="Search now points to data/courses/notes.md.")
        hit = next(h for h in rows[-1]["matches"] if h["document_id"] == ident)
        assert hit["current_path"] == "data/courses/notes.md"
        assert not (root/"data/search/notes.md").exists()
        (out/"excerpts.json").write_text(json.dumps(rows[-1]["matches"], indent=2), encoding="utf-8")
        seed(root,"later")
        await turn("I added files. Organize only the new ones.", calls("ls",dict(path="input")),
                   *organize({"card.md":"search/card.md","reminder.txt":"workflows/reminder.txt"}),
                   answer="Added card.md and reminder.txt.")
        await turn("Try moving the agents notes to courses. Check invalid line input too.",
                   calls("move",dict(source="data/agents/notes.md", destination="data/courses/notes.md")),
                   calls("head",dict(path="data/agents/notes.md",n=0)),
                   answer="Name conflict. Use agent-notes.md instead? Line count must be positive.",failures=2)
        assert len(ws.documents()) == 12
        assert not any(p.is_file() for p in (root/"input").rglob("*"))
        for d in ws.documents().values():
            key = d["original_path"].removeprefix("input/")
            src = next(p for b in ("initial","later") if (p:=FIXTURES/b/key).exists())
            assert digest(src) == digest(ws.path(d["current_path"])) == d["content_hash"]
        print("Verified 12 documents and 3 excerpts in", out)


if __name__ == "__main__":
    asyncio.run(replay())
