"""Blocking LangGraph agents with shared resource accounting and isolated threads."""
import asyncio
from collections import ChainMap
from contextlib import asynccontextmanager
import json
import os
import time

from langchain_core.messages import HumanMessage,AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langchain_openai import ChatOpenAI
import httpx
from lab.cli import build_agent
from lab.qwen import credentials,MODEL,URL
from lab.tools import bridge,EXPECTED,bindings
from harness.agent import Guard
from harness.state import Task,Stop,sha,encode,validate
from .seed import restore

NAMES=EXPECTED|{"publish_level","navigate","ranked","all_matches","level_counts"}
LIMITS=dict(tokens=1200000,steps=120,tools=650,seconds=2700,output=2048,preview=2050,
            aggregate=2600,tool_timeout=240,model_timeout=100)


class NavigationGuard(Guard):
    """Retry missing output before a blank answer reaches the graph."""
    async def awrap_model_call(self,request,handler):
        t=self.t
        root=t.owner.s
        job=root["jobs"].get(t.context.get("job"))
        if t.role=="main" and job and job["kind"]=="exhaustive":
            # A partial return is a stopping boundary. Resume only on the next user turn.
            request=request.override(tools=[])

        async def dispatch(req):
            if not root.get("template_option_disabled") and isinstance(req.model,ChatOpenAI):
                settings=dict(req.model_settings)
                settings["extra_body"]={"chat_template_kwargs":{"enable_thinking":False}}
                try:
                    return await handler(req.override(model_settings=settings))
                except Exception as e:
                    if getattr(e,"status_code",None) in (400,422):
                        # The normal charged transport retry uses the original API fields.
                        root["template_option_disabled"]=True
                        t.save("template_fallback",status=e.status_code)
                    raise
            return await handler(req)

        required=t.role in ("ingest","topics") and len(request.tools)==1
        req=request
        for attempt in range(3):
            response=await super().awrap_model_call(req,dispatch)
            msg=response.result[-1]
            if msg.tool_calls or (not required and str(msg.content or "").strip()):
                return response
            if attempt==2:
                break
            directive=("Invoke "+request.tools[0].name+" now. Return only that tool call. "
                       "For summaries use one short phrase per file." if required else
                       "Give the next single tool call or a brief supported answer now.")
            t.save("empty_retry",step=t.used["steps"],reason=msg.response_metadata.get("finish_reason"),
                   retry=attempt+1,expected=request.tools[0].name if required else "answer or action")
            prefix="Proceed directly. " if attempt==0 else "Skip all explanation. "
            system=request.system_message.model_copy(update={"content":
                    request.system_message.content+"\n"+prefix+directive+" /no_think"})
            req=request.override(system_message=system)
        if required:
            raise Stop("No usable import tool call after retries. Resume this folder.")
        return response


def live_model(token=None):
    if not URL:
        raise ValueError("Set QWEN_BASE_URL in .env")
    return ChatOpenAI(api_key=token or credentials(),model=MODEL,base_url=URL,
                      max_tokens=LIMITS["output"],temperature=0,max_retries=0,use_responses_api=False,
                      http_client=httpx.Client(trust_env=False,timeout=100),
                      http_async_client=httpx.AsyncClient(trust_env=False,timeout=100))


def task(name,create=False,limits=None,carry=True):
    t=Task("nav-"+name,create=create,kind="navigation",goal="Corpus "+name,limits={**LIMITS,**(limits or {})})
    t.ws.move_limit=1024*1024
    if create:
        t.s.update(threads={},jobs={},imports={},turns=[],scans={},batches={},sources={},corpus=name,
                   index="itmo-lab3-"+sha(name+str(time.time_ns()))[:16])
        if carry:
            restore(t.ws)
        t.save("new_corpus",name=name)
    return t


class View:
    def __init__(self,t,thread):
        self.owner=t
        self.context=t.s["threads"].setdefault(thread,dict(cut=0,summary="",progress="",
                                    observations=[],evidence={},chat_tail=""))
        self.s=ChainMap(self.context,t.s)

    def __getattr__(self,name):
        return getattr(self.owner,name)


class Runtime:
    def __init__(self,t,model,specs,rpc,saver):
        self.t,self.model,self.saver=t,model,saver
        self.call=rpc
        self.lab={x.name:x for x in bindings(t.ws,{k:specs[k] for k in EXPECTED},rpc)}

    async def rpc(self,name,**args):
        t=self.t
        t.reserve(tools=1)
        try:
            r=await self.call(name,args)
        except Exception as err:
            t.save("rpc_error",name=name,error=type(err).__name__,args=args)
            raise
        t.save("mcp",name=name,args=args,artifact=t.artifact(encode(r)),
               count=len(r.get("items",[])),cursor=r.get("next"))
        return r

    async def agent(self,role,thread,system,tools,question,guard=NavigationGuard):
        t=self.t
        view=View(t,thread)
        prev=getattr(t,"role","runner"),getattr(t,"thread",t.name)
        t.role,t.thread=role,thread
        try:
            graph=build_agent(self.model,tools,system=system,middleware=[guard(view)],checkpointer=self.saver)
            cfg={"configurable":{"thread_id":thread},"recursion_limit":100}
            snapshot=await graph.aget_state(cfg)
            if snapshot.next:
                t.save("continue_graph",nodes=list(snapshot.next))
                if view.context.get("question")!=question:
                    raise Stop("Resume the unfinished request before changing it")
                inp=None
            else:
                view.context["question"]=question
                if role=="main":
                    view.context["pending"]=True
                inp={"messages":[HumanMessage(content=question)]}
                t.save("question",text=question)
            result=await graph.ainvoke(inp,cfg,durability="sync")
            msg=result["messages"][-1]
            text=msg.content if isinstance(msg.content,str) else str(msg.content)
            view.context["chat_tail"]=(question+" "+text)[-450:]
            t.save("response",answer=text)
            return text
        finally:
            t.role,t.thread=prev


@asynccontextmanager
async def session(t,model,raise_limits=None):
    with t.exclusive():
        if t.s["status"]=="cancelled":
            raise Stop("Cancelled corpus")
        if raise_limits:
            if any(k not in t.limits or v<t.limits[k] for k,v in raise_limits.items()):
                raise ValueError("Only increase existing limits")
            validate({**t.limits,**raise_limits},t.s["actual_window"])
            t.limits.update(raise_limits)
        if t.s["attempts"]:
            t.used["restarts"]+=1
        t.s.update(attempts=t.s["attempts"]+1,status="running",reason="",
                   provider=getattr(model,"model_name","fixture"))
        t.clock=time.monotonic()
        os.environ["ES_INDEX"]=t.s["index"]
        t.save("open",usage=t.used,limits=t.limits,model=getattr(model,"model_name","fixture"))
        try:
            t.check()
            async with AsyncSqliteSaver.from_conn_string(str(t.box.path("graph.db"))) as saver:
                async with bridge(t.ws,module="navigation.server",expected=NAMES) as (specs,rpc):
                    if set(specs)!=NAMES:
                        raise Stop("MCP discovery failed")
                    session=Runtime(t,model,specs,rpc,saver)
                    yield session
            t.s["status"]="ready"
        except (Exception,asyncio.CancelledError,KeyboardInterrupt) as e:
            while isinstance(e,BaseExceptionGroup):
                e=e.exceptions[0]
            t.s.update(status="paused" if isinstance(e,Stop) else "failed",reason=str(e)[:180] if isinstance(e,Stop) else type(e).__name__)
            raise e
        finally:
            t.save("close",status=t.s["status"],usage=t.used,reason=t.s["reason"])
            t.clock=None
            t.export()
