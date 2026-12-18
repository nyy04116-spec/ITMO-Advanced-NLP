"""Offline invariants for the three-level catalog and resumable scans."""
from pathlib import Path
import pytest
from harness.corpus import page as old_page
from navigation.runtime import task
from navigation.ingest import stage
from navigation.model import build,span_text,pieces,page,manifest
from navigation.scan import report
from navigation.seed import document,CARDS
from navigation.agents import readers
from types import SimpleNamespace


@pytest.fixture
def corpus(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    t=task("test",True)
    yield t
    t.db.close()


def test_old_ids_and_empty_file(corpus):
    docs=corpus.ws.documents()
    assert len(docs)==12
    old={d["document_id"] for d in docs.values() if d["lab1_status"]!="empty"}
    assert len(old)==11
    for ident in old:
        assert pieces(corpus.ws,docs[ident])
    blank=next(d for d in docs.values() if d["lab1_status"]=="empty")
    assert build(corpus.ws,blank,"empty")== (None,[])


def test_all_lines_and_prevent_changed_source(corpus):
    ws=corpus.ws
    p=ws.path("input/old.md")
    p.write_text("\n".join(old_page(i) for i in range(1,511)),encoding="utf8")
    with pytest.raises(ValueError):
        ws.read("input/old.md")
    d=ws.move("input/old.md","data/retrieval/old.md")
    meta,parts=build(ws,d,"Long research fieldbook")
    assert len(parts)==510
    assert [x for f in parts for x in f["text"].split("\n")]==pieces(ws,d)
    assert len(set(x["key"] for x in parts))==510
    assert manifest({meta["key"]:meta})[0]["fragments"]==510
    assert span_text(ws,meta,meta["sections"][-1])["start_line"]==4073
    ws.path(meta["current_path"]).write_text("corrupt",encoding="utf8")
    with pytest.raises(ValueError):
        span_text(ws,meta,meta["sections"][0])


def test_stage_idempotent_and_confined(corpus):
    f=Path("incoming")
    f.mkdir()
    (f/"sample.md").write_text(document("ST-01",CARDS["storage"][0],True),encoding="utf8")
    a=stage(corpus,"incoming")
    before=corpus.used["bytes"]
    assert a==stage(corpus,"incoming") and len(corpus.s["imports"])==1
    assert before==corpus.used["bytes"]
    for bad in ["..",".",".lab2","../outside"]:
        with pytest.raises(ValueError):
            stage(corpus,bad)


def test_pagination_and_scope():
    assert page(list(range(8)),6,2)==dict(items=[6,7],total=8,next=None)
    with pytest.raises(ValueError):
        page([1],-1,2)
    rows=[dict(fragment_id=f"doc:{i}",start_line=i,end_line=i) for i in range(1,5)]
    s=dict(scope=[dict(document_id="doc")],parts={"doc":rows},cursors={"doc":2},errors=[],
           visited={x["fragment_id"]:x for x in rows[:2]},mentions=[],pages={},queries_done=True)
    assert report(s)["uncovered"]=={"doc":rows[2:]}
    assert report(s)["status"]=="partial"
    s["visited"].update({x["fragment_id"]:x for x in rows[2:]})
    s["queries_done"]=False
    assert report(s)["status"]=="partial"
    s["queries_done"]=True
    assert report(s)["status"]=="complete"


def test_ranked_tools_are_not_shared(corpus):
    rt=SimpleNamespace(t=corpus)
    assert {x.name for x in readers(rt,False)}=={"browse","artifact_read"}
    assert "search" in {x.name for x in readers(rt,True)}


def test_batch_scope_and_loop_limit(corpus,monkeypatch):
    import asyncio
    from langchain_core.messages import AIMessage,HumanMessage,ToolMessage
    from navigation.runtime import NavigationGuard
    from langchain_core.messages import SystemMessage
    from harness.state import Stop
    from navigation.ingest import BatchGuard
    names=["load_skill","inspect_batch","organize_batch","ls","read"]
    history=[HumanMessage(content="Only these four cards")]
    async def capture(self,request,handler):
        return [x.name for x in request.tools]
    monkeypatch.setattr(NavigationGuard,"awrap_model_call",capture)
    req=SimpleNamespace(messages=history,tools=[SimpleNamespace(name=n) for n in names],
                        system_message=SystemMessage(content="test"))
    req.override=lambda **kw: SimpleNamespace(**{**vars(req),**kw})
    def available():
        return asyncio.run(BatchGuard(corpus).awrap_model_call(req,None))
    assert available()==["load_skill"]
    for tool,expected in [("load_skill","inspect_batch"),("inspect_batch","organize_batch")]:
        history.extend([AIMessage(content=""),ToolMessage(name=tool,content="{}",tool_call_id=tool)])
        assert available()==[expected]
    history.extend([AIMessage(content="",response_metadata={"finish_reason":"length"}),
                    HumanMessage(content="Retry this batch")])
    assert available()==["organize_batch"]
    history.extend(AIMessage(content="") for _ in range(7))
    with pytest.raises(Stop,match="Batch stalled"):
        available()


@pytest.mark.parametrize("unsupported,blanks",[(False,1),(True,1),(False,3)])
def test_empty_qwen_replies(corpus,unsupported,blanks):
    """Exercise the actual client, middleware, agent graph and move against synthetic HTTP replies."""
    import asyncio
    import json
    import httpx
    from langchain_openai import ChatOpenAI
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from navigation.runtime import Runtime
    from navigation.ingest import batch
    from harness.state import Stop
    requests=[]
    published=[]
    Path("incoming").mkdir()
    Path("incoming/a.md").write_text("# Checkpoints\nPreserve the latest durable copy.",encoding="utf8")
    keys=stage(corpus,"incoming")
    async def respond(req):
        body=json.loads(req.content)
        name=body["tools"][0]["function"]["name"]
        requests.append((name,body))
        if unsupported and len(requests)==1:
            return httpx.Response(400,json={"error":{"message":"unsupported field","type":"invalid_request_error"}})
        args={"load_skill":{"name":"organize_files"},"inspect_batch":{},
              "organize_batch":{"decisions":[{"file":"a.md","category":"storage",
                                              "summary":"Keep the latest durable copy."}]}}[name]
        blank=name=="organize_batch" and sum(n==name for n,_ in requests)<=blanks
        msg={"role":"assistant","content":""}
        if not blank:
            msg["tool_calls"]=[dict(id="call"+str(len(requests)),type="function",
                                    function=dict(name=name,arguments=json.dumps(args)))]
        output=2048 if blank else 50
        return httpx.Response(200,json=dict(id="mock",object="chat.completion",created=1,model="qwen3.8-27b",
            choices=[dict(index=0,message=msg,finish_reason="length" if blank else "tool_calls")],
            usage=dict(prompt_tokens=1404,completion_tokens=output,total_tokens=1404+output)))
    async def rpc(name,args):
        assert name=="publish_level"
        doc=args["document_id"]
        published.append(doc)
        return dict(document_id=doc,path=corpus.ws.documents()[doc]["current_path"])
    async def replay():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model=ChatOpenAI(api_key="fixture",base_url="http://fixture.invalid/v1",model="qwen3.8-27b",
                             http_async_client=client,max_retries=0,max_tokens=2048,use_responses_api=False)
            async with AsyncSqliteSaver.from_conn_string("test.db") as saver:
                from lab.tools import EXPECTED
                specs={n:(n,{"type":"object","properties":{}}) for n in EXPECTED}
                rt=Runtime(corpus,model,specs,rpc,saver)
                await batch(rt,keys)
    if blanks==3:
        with pytest.raises(Stop,match="No usable import"):
            asyncio.run(replay())
        assert not published and corpus.s["imports"][keys[0]]["status"]=="pending"
    else:
        asyncio.run(replay())
        assert published==[corpus.s["imports"][keys[0]]["document_id"]]
    assert requests[0][1]["chat_template_kwargs"]=={"enable_thinking":False}
    assert ("chat_template_kwargs" in requests[-1][1])== (not unsupported)
    assert sum(n=="inspect_batch" for n,_ in requests)==1
    assert sum(n=="organize_batch" for n,_ in requests)==min(3,blanks+1)
    assert corpus.used["steps"]==len(requests)
    assert corpus.used["tokens"]>=3452*blanks


def test_live_source_review():
    from navigation.review import LIVE,review
    assert review()==(LIVE/"review.md").read_text(encoding="utf8")


def test_compaction_keeps_the_active_question(corpus):
    from navigation.runtime import View,NavigationGuard
    from langchain_core.messages import HumanMessage,AIMessage,SystemMessage,ToolMessage
    from lab.replay import calls
    view=View(corpus,"main")
    view.context["question"]="Find every marker"
    action=calls("browse",{"level":"L2"})
    req=SimpleNamespace(system_message=SystemMessage(content="Use sources"),tools=[],
        messages=[HumanMessage(content="Old time allowance"),AIMessage(content="X"*10000),
                  HumanMessage(content="Find every marker"),action,
                  ToolMessage(content="result",tool_call_id=action.tool_calls[0]["id"])])
    messages,_=NavigationGuard(view).context(req)
    assert corpus.used["compactions"]==1
    assert [m.content for m in messages if isinstance(m,HumanMessage)][-1]=="Find every marker"
    assert all(m.content!="Old time allowance" for m in messages)
    assert messages[-1].tool_call_id==messages[-2].tool_calls[0]["id"]


@pytest.mark.parametrize("archive,provider",[("lab3-fixture","fixture"),("lab3-live","qwen3.8-27b")])
def test_archived_demo(archive,provider):
    import json
    root=Path(__file__).resolve().parents[1]/"evidence"/archive
    def read(name):
        return json.loads((root/name).read_text(encoding="utf8"))
    def rows(name):
        return [json.loads(x) for x in (root/name).read_text(encoding="utf8").splitlines()]
    assert read("session.json")["provider"]==provider
    first=read("initial.json")
    full=read("L0.json")
    assert len(first)==43 and len(full)==45 and all(x in full for x in first)
    l1=read("L1.json")
    l2={x["fragment_id"]:x for x in rows("L2.jsonl")}
    assert len(l2)==215
    assert len(l1)==len(full)
    for d in full:
        sections=l1[d["document_id"]]["sections"]
        prev=0
        for section in sections:
            part=l2[section["fragment_id"]]
            assert part["document_id"]==d["document_id"]
            assert part["start_line"]==prev+1
            prev=part["end_line"]
    checks=read("controls.json")
    assert {(c["level"],c["method"]) for c in checks}=={
        (level,m) for level in ("L1","L2") for m in ("vector","grep","fulltext")}
    assert all(c["source"]==l2[c["source"]["fragment_id"]] for c in checks)
    early,final=read("partial.json"),read("complete.json")
    assert len(early["visited"])==7 and sum(map(len,early["uncovered"].values()))==41
    assert final["visited"][:7]==early["visited"]
    assert len({r["fragment_id"] for r in final["visited"]})==48 and not final["uncovered"]
    assert all([x["offset"] for x in final["pages"][k]]==[0,2,4,6] for k in ("L2-grep","L2-fulltext"))
    assert [x["text"].split()[0] for x in final["mentions"]]==[f"LIMIT-R{n:02d}" for n in range(1,9)]
    trace=rows("trace.jsonl")
    assert len([x for x in trace if x["event"]=="visited"])==48
    assert not any(x["agent"]=="exhaustive" and x.get("name") in ("ranked","search") for x in trace)
    assert len({x["purpose"] for x in trace if x["event"]=="search_round" and x["agent"]=="deep"})>=2
    assert all(x["usage"]["steps"]>0 for x in trace if x["event"]=="open" and x["usage"]["restarts"])
    assert all(x["total_reserved"]<=12000 for x in trace if x["event"]=="model_start")
