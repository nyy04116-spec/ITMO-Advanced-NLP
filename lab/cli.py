"""One prebuilt LangGraph agent per CLI session."""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from .files import Workspace
from .tools import bridge, bindings, prompt
from .qwen import MODEL, URL, credentials


def build_agent(model,tools,system=None,**options):
    return create_agent(model=model,tools=tools,system_prompt=system or prompt(),**options)


class Conversation:
    def __init__(self, model, tools, trace, label, limit=60):
        self.graph = build_agent(model, tools)
        self.history = []
        self.trace = Path(trace)
        self.trace.parent.mkdir(parents=True, exist_ok=True)
        self.label, self.limit = label, limit

    def log(self, run_id, node, **data):
        row = dict(time=datetime.now(timezone.utc).isoformat(), run_id=run_id,
                   model=self.label, node=node, **data)
        with self.trace.open("a", encoding="utf-8") as f:
            print(json.dumps(row, ensure_ascii=False), file=f)

    async def turn(self, question):
        run_id = str(uuid.uuid4())
        new = [HumanMessage(content=question)]
        self.log(run_id, "user", content=question)
        try:
            async with asyncio.timeout(480):
                async for chunk in self.graph.astream(
                    {"messages":self.history + new},
                    config={"recursion_limit":self.limit, "run_id":uuid.UUID(run_id)},
                    stream_mode="updates"):
                    for node, update in chunk.items():
                        if not update:
                            continue
                        for msg in update.get("messages", []):
                            new.append(msg)
                            extra = {}
                            if isinstance(msg, AIMessage):
                                extra.update(tool_calls=msg.tool_calls, usage=msg.usage_metadata)
                            if isinstance(msg, ToolMessage):
                                extra.update(tool_call_id=msg.tool_call_id, name=msg.name)
                            self.log(run_id, node, content=msg.content, **extra)
            if not isinstance(new[-1], AIMessage) or new[-1].tool_calls:
                raise RuntimeError("Incomplete graph response")
        except Exception as e:
            self.log(run_id, "interrupted", error=type(e).__name__)
            # An incomplete tool batch cannot be appended to the next chat request.
            raise
        self.history.extend(new)
        self.log(run_id, "end")
        return new[-1].content


def course_model(key):
    # Keep VPN routing consistent with the successful direct diagnostic.
    return ChatOpenAI(model=MODEL, api_key=key, base_url=URL, timeout=90,
                      http_client=httpx.Client(trust_env=False, timeout=90),
                      http_async_client=httpx.AsyncClient(trust_env=False, timeout=90),
                      max_retries=1, temperature=0, max_tokens=2048, use_responses_api=False)


async def main():
    ws = Workspace("workspace")
    model = course_model(credentials())
    async with bridge(ws) as (specs, rpc):
        session = Conversation(model, bindings(ws, specs, rpc),
                               Path("runs") / f"chat-{uuid.uuid4()}.jsonl", MODEL)
        print("Trace:", session.trace, "| MCP:", sorted(specs), "| exit to close")
        while True:
            try:
                q = (await asyncio.to_thread(input, "> ")).strip()
            except EOFError:
                return
            if q.lower() in ("exit","quit"):
                return
            if not q:
                continue
            try:
                print(await session.turn(q))
            except Exception as e:
                print(type(e).__name__, "Turn stopped. Recheck workspace before retrying.")


if __name__ == "__main__":
    asyncio.run(main())
