"""Repository search and public README retrieval. No arbitrary URL input."""
import asyncio
import re
import json
from urllib.parse import quote, urljoin, urlsplit

import httpx

from .state import Stop, sha, encode
from .corpus import record

API="https://api.github.com/search/repositories"


def fixture(query):
    # A fixed discovery set shared by all test queries, with duplicates.
    rows=[(f"Fixture {n}",f"https://fixture.invalid/{n}", "Teaching storage project") for n in range(60)]
    return rows+rows[:4]


def allowed(url, test=False):
    u=urlsplit(url)
    hosts={"fixture.invalid"} if test else {"raw.githubusercontent.com"}
    if u.scheme!="https" or u.netloc not in hosts:
        raise ValueError("Destination outside provider")


class Research:
    def __init__(self,t,transport=None):
        self.t=t
        self.test=t.s["provider"]=="fixture"
        self.transport=transport

    async def get(self,url,provider=False):
        t=self.t
        for attempt in range(t.limits["retries"]+1):
            t.check()
            room=t.limits["bytes"]-t.used["bytes"]
            if room<=0:
                raise Stop("bytes budget")
            if not provider:
                allowed(url,self.test)
            elif urlsplit(url).netloc!="api.github.com":
                raise ValueError("Unexpected provider")
            t.reserve(**{"searches" if provider else "http":1})
            t.save("http_attempt",url=url,provider=provider,attempt=attempt+1)
            try:
                timeout=min(t.limits["http_timeout"],t.remaining())
                async with asyncio.timeout(timeout), httpx.AsyncClient(
                    transport=self.transport,trust_env=False,follow_redirects=False,
                    headers={"User-Agent":"ITMO-Research-Lab/2","Accept-Encoding":"identity"},
                    timeout=timeout) as client:
                    async with client.stream("GET",url) as r:
                        if r.is_redirect:
                            if provider:
                                raise ValueError("Unexpected provider redirect")
                            return None,urljoin(url,r.headers["location"])
                        r.raise_for_status()
                        chunks=bytearray()
                        async for piece in r.aiter_bytes(8192):
                            t.check()
                            accepted=min(len(piece),t.limits["bytes"]-t.used["bytes"])
                            t.used["bytes"]+=accepted
                            t.save()
                            if accepted<len(piece):
                                raise Stop("bytes budget")
                            chunks.extend(piece)
                            if len(chunks)>t.limits["page_bytes"]:
                                raise ValueError("Response exceeds page limit")
                        return chunks.decode("utf8",errors="replace"),None
            except (httpx.HTTPError, TimeoutError) as exc:
                t.s["errors"].append(dict(url=url,error=type(exc).__name__,attempt=attempt+1))
                t.save("request_error",error=type(exc).__name__)
                if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code<500 and exc.response.status_code!=429:
                    raise
                if attempt==t.limits["retries"]:
                    raise
                await asyncio.sleep(min(.2*2**attempt,2))

    async def search(self,query):
        t=self.t
        query=" ".join(query.split())
        if not 2<=len(query)<=160:
            raise ValueError("Query length must be 2..160")
        q=next((a for a in t.s["queries"] if a["query"].casefold()==query.casefold()),None)
        if q and q.get("result"):
            return json.loads(t.read_artifact(q["result"]))
        if q is None:
            q={"query":query,"status":"pending","after_reads":sum(
               x["status"]=="done" for x in t.s["queue"].values())}
            t.s["queries"].append(q)
            t.save("query",query=query)
        if self.test:
            t.reserve(searches=1)
            hits=fixture(query)
        else:
            body,_=await self.get(str(httpx.URL(API,params={"q":query,"per_page":8})),True)
            hits=[]
            for item in json.loads(body)["items"]:
                repo=item["full_name"]
                if not re.fullmatch(r"[\w.-]+/[\w.-]+",repo):
                    continue
                branch=quote(item["default_branch"],safe="/")
                hits.append((repo,f"https://raw.githubusercontent.com/{repo}/{branch}/README.md",
                             (item.get("description") or "")[:140]))
        results=[]
        queue=t.s["queue"]
        by_url={v["url"].lower():k for k,v in queue.items()}
        for title,url,snip in hits:
            k=by_url.get(url.lower())
            if not k:
                k=f"U{len(queue)+1}"
                by_url[url.lower()]=k
                queue[k]=dict(title=title,url=url,snippet=snip,queries=[],status="pending",
                              reason="Unselected at current coverage boundary")
            if query in queue[k]["queries"]:
                continue
            queue[k]["queries"].append(query)
            results.append(dict(id=k,title=title,url=url,snippet=snip))
        q.update(status="done",result=t.artifact(encode(results)))
        t.save("discovered",count=len(results),queue=len(queue))
        return results

    async def fetch(self,source,reason):
        t=self.t
        row=t.s["queue"][source]
        if row["status"]=="done":
            t.save("cache_hit",source=source)
            return self.view(source)
        if not reason.strip():
            raise ValueError("Give a selection reason")
        row.update(status="running",reason=reason[:300])
        t.save("selected",source=source,reason=row["reason"])
        url=row["url"]
        try:
            for n in range(t.limits["redirects"]+1):
                allowed(url,self.test)
                other=next((x for x in t.s["queue"].values() if x.get("final_url")==url and x["status"]=="done"),None)
                if other:
                    body=t.read_artifact(other["body"])
                    break
                body,redirect=await self.get(url)
                if not redirect:
                    break
                t.save("redirect",original=url,target=redirect)
                url=redirect
            else:
                raise ValueError("Redirect limit")
            if not body.strip():
                raise ValueError("Empty response")
            row.update(status="done",final_url=url,body=t.artifact(body),content_hash=sha(body))
            t.save("page_saved",source=source,artifact_id=row["body"],length=len(body))
            return self.view(source)
        except (Stop,asyncio.CancelledError):
            row.update(status="pending")
            t.save("deferred",source=source)
            raise
        except Exception as e:
            row.update(status="error",reason=reason[:160]+" / "+str(e)[:160])
            t.s["errors"].append(dict(source=source,error=type(e).__name__))
            t.save("page_error",source=source,reason=row["reason"])
            raise

    def view(self,source):
        q=self.t.s["queue"][source]
        return dict(source=source,body_artifact=q["body"],url=q["final_url"],
                    text=self.t.read_artifact(q["body"]))

    def cite(self,source,quote):
        row=self.t.s["queue"][source]
        text=self.t.read_artifact(row["body"])
        quote=quote.strip()
        if not 12<=len(quote)<=240 or quote not in text:
            raise ValueError("Quote 12..240 consecutive characters from a fetched page, not its snippet")
        pos=text.index(quote)
        line=text.count("\n",0,pos)+1
        end=line+quote.count("\n")
        key=record(self.t,row["final_url"],f"lines {line}-{end}, offset {pos}",quote,
                   artifact_id=row["body"],content_hash=row["content_hash"],source_id=source)
        return dict(evidence_id=key,quote=quote)
