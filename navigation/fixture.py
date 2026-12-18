"""Deterministic integration-test double. Never used by the Qwen launcher."""
import json
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage
from langchain_core.outputs import ChatGeneration,ChatResult
from lab.replay import Script,calls
from .seed import CARDS


class Offline(Script):
    def _generate(self,messages,stop=None,run_manager=None,**kwargs):
        msg=self.choose(messages)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def choose(self,messages):
        last=messages[-1]
        name=getattr(last,"name",None)
        if "You organize" in messages[0].content:
            if isinstance(last,HumanMessage):
                inspected=[m for m in messages if isinstance(m,ToolMessage) and m.name=="inspect_batch"]
                if not inspected:
                    return calls("load_skill",{"name":"organize_files"})
                last=inspected[-1]
                name=last.name
            if name=="load_skill":
                return calls("inspect_batch",{})
            if name=="inspect_batch":
                rows=json.loads(last.content)
                choices=[]
                for row in rows:
                    opening=row["opening"]
                    cat=next((k for k,group in CARDS.items() if any(x[0] in opening for x in group)),
                             "retrieval" if "Bilingual" in opening else "orchestration")
                    choices.append(dict(file=row["file"],category=cat,summary=opening[:105]))
                return calls("organize_batch",{"decisions":choices})
            if name=="organize_batch" and "accepted" in last.content:
                return AIMessage(content="Indexed.")
            raise RuntimeError(str(last.content)[:400])
        return dialogue(messages)


def dialogue(messages):
    import re
    system=messages[0].content
    last=messages[-1]
    name=getattr(last,"name",None)
    if "exhaustive reader" in system:
        return calls("traverse",dict(folder="storage",literal="LIMIT-R",terms="Limitation"))
    if "Split it" in system:
        if isinstance(last,HumanMessage):
            return lookup("ST-01")
        if name=="search":
            hit=json.loads(last.content)["items"][-1]
            return calls("browse",dict(level="L2",fragment_id=hit["fragment_id"]))
        if name=="browse" and "ST-01" in last.content:
            return lookup("ST-08")
        return AIMessage(content="ST-01 allows 11 minutes, ST-08 allows 32 minutes [E2, E4].")
    if isinstance(last,HumanMessage):
        q=last.content
        if "delegate" in q.lower() or "Resume" in q:
            job=re.search(r"job-[0-9a-f]+",q)
            return calls("delegate",dict(kind="deep" if "deep" in q else "exhaustive",
                        assignment=q,resume_id=job.group() if job else ""))
        if "verification" in q:
            return calls("search",dict(method="grep",level="L2",query="Run 3 independent trials",
                         folder="storage",purpose="How many trials?"))
        return lookup("ST-01")
    if name=="delegate":
        if '"error":' in last.content:
            raise RuntimeError(last.content[:200])
        return AIMessage(content="See the child findings and evidence below.")
    if name=="search":
        return AIMessage(content="3 trials." if "Run 3" in last.content else "11 minutes [E2].")
    raise RuntimeError(str(last)[:250])


def lookup(code):
    return calls("search",dict(method="grep",level="L2",query=code,purpose="What is the limit for "+code+"?"))
