"""Deterministic integration driver. Never used for a live model run."""
from langchain_core.messages import AIMessage, ToolMessage
from lab.replay import Script,calls


class Fixture(Script):
    mode:str="local"

    def _generate(self,messages,stop=None,run_manager=None,**kwargs):
        # Choose the next fixture action from persisted observations, including after restart.
        import json
        from langchain_core.outputs import ChatGeneration, ChatResult
        last=messages[-1]
        if self.mode=="local":
            if not isinstance(last,ToolMessage):
                msg=calls("library",{})
            elif last.name=="library":
                msg=calls("locate",dict(doc="D1",pattern="CONTROL"))
            elif last.name=="locate":
                msg=calls("read_range",dict(doc="D1",first=1,last=1))
            else:
                import re
                text=last.content
                n=int(re.search(r'"E(\d+)"',text)[1])
                steps=[("D1",1),("D1",121),("D1",250),("D1",381),("D1",510),("D2",1),("D3",1)]
                if n<len(steps):
                    d,p=steps[n]
                    msg=calls("read_range",dict(doc=d,first=p,last=p))
                else:
                    msg=AIMessage(content="Fixture coverage [E1] [E2] [E3] [E4] [E5] [E6] [E7].")
        else:
            if not isinstance(last,ToolMessage):
                msg=calls("web_search",dict(query="checkpoint storage"))
            elif last.name=="web_search":
                i=2 if any("Fixture fact" in str(m.content) for m in messages) else 1
                msg=calls("web_fetch",dict(source=f"U{i}",reason="storage comparison"))
            elif last.name=="web_fetch":
                import re
                n=int(re.search(r'"source":\s*"U(\d+)"',last.content)[1])
                msg=calls("cite",dict(source=f"U{n}",quote=f"Fixture fact for project {n}"))
            else:
                n=int(json.loads(last.content)["evidence_id"][1:])
                if n==1:
                    msg=calls("web_search",dict(query="storage limitations"))
                elif n<5:
                    msg=calls("web_fetch",dict(source=f"U{n+1}",reason="coverage"))
                else:
                    msg=AIMessage(content="Fixture coverage [E1] [E2] [E3] [E4] [E5].")
        return ChatResult(generations=[ChatGeneration(message=msg)])
