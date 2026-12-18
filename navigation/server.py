"""Extend the Lab 1 stdio server. Only this process connects to Elasticsearch."""
import json
from lab.server import mcp,ws,client,index
from .embedding import embed
from .model import load,build,atomic,manifest,totals,select,span_text,page,pieces

IDX=index+"-levels"
client.timeout=30


def es(method,suffix="",**kwargs):
    r=client.request(method,"/"+IDX+suffix,**kwargs)
    r.raise_for_status()
    return r.json()


def create():
    if client.head("/"+IDX).status_code==404:
        props={k:dict(type="keyword") for k in ("document_id","fragment_id","key","category","level","content_hash")}
        props["text"]={"type":"text"}
        props["vector"]={"type":"dense_vector","dims":384,"index":False}
        es("PUT",json={"settings":{"number_of_replicas":0},"mappings":{"properties":props}})


@mcp.tool()
def publish_level(document_id:str,summary:str) -> dict:
    """Build and upsert a complete L1/L2 document from its catalog ID and checked summary."""
    d=ws.documents()[document_id]
    meta,fragments=build(ws,d,summary)
    if not meta:
        return {"empty":True}
    create()
    rows=[meta]+fragments
    vectors=embed([x["text"] for x in rows])
    encoded=[]
    for row,v in zip(rows,vectors,strict=True):
        encoded.append(json.dumps({"index":{"_id":row["key"]}}))
        encoded.append(json.dumps(dict(**row,vector=v),ensure_ascii=False))
    result=es("POST","/_bulk",content=("\n".join(encoded)+"\n").encode(),
              params={"refresh":"true"},headers={"Content-Type":"application/x-ndjson"})
    if result.get("errors") or len(result["items"])!=len(rows):
        raise RuntimeError("Partial index write, retry with identical keys")
    nav=load(ws)
    nav[document_id]=meta
    atomic(ws,"navigation.json",nav)
    atomic(ws,"manifest.json",manifest(nav))
    return dict(document_id=document_id,fragments=len(fragments),path=meta["current_path"])


@mcp.tool()
def navigate(level:str="L0",document_id:str="",folder:str="",cursor:int=0,size:int=3,
             fragment_id:str="",start_line:int=0,end_line:int=0) -> dict:
    """Page the catalog or a document's sections. L2 supports ID, neighboring pages and lines."""
    nav=load(ws)
    if level=="L0":
        rows=select(nav,folder,document_id)
        result=dict(folders=sorted({x["category"] for x in nav.values()}),**page(manifest({r["key"]:r for r in rows}),cursor,size))
        if ws.path("L0.json").exists():
            index=json.loads(ws.path("L0.json").read_text(encoding="utf8"))
            result.update(latest_report=index.get("latest"),reports=page(index["reports"],cursor,size))
        return result
    if fragment_id:
        parent=fragment_id.rsplit(":",1)[0]
        if document_id and document_id!=parent:
            raise ValueError("Wrong parent")
        document_id=parent
    d=nav[document_id]
    sections=d["sections"]
    if level=="L1":
        return dict(document_id=document_id,title=d["title"],description=d["description"],
                    summary=d["summary"],**page(sections,cursor,size))
    if level!="L2":
        raise ValueError("Choose L0, L1 or L2")
    if fragment_id:
        idx=next(i for i,s in enumerate(sections) if s["fragment_id"]==fragment_id)
        return dict(total=len(sections),items=[span_text(ws,d,sections[idx])],
                    previous=sections[idx-1]["fragment_id"] if idx else None,
                    next=sections[idx+1]["fragment_id"] if idx+1<len(sections) else None)
    if start_line or end_line:
        if not 1<=start_line<=end_line<=sections[-1]["end_line"]:
            raise ValueError("Bad range")
        sections=[dict(x,start_line=max(start_line,x["start_line"]),end_line=min(end_line,x["end_line"]))
                  for x in sections if x["start_line"]<=end_line and x["end_line"]>=start_line]
    result=page(sections,cursor,size)
    result["items"]=[span_text(ws,d,x) for x in result["items"]]
    return result


def literal(nav,query,level,folder,document_id):
    out=[]
    for d in select(nav,folder,document_id):
        for s in ([None] if level=="L1" else d["sections"]):
            raw=d["text"] if not s else span_text(ws,d,s)["text"]
            for n,line in enumerate(raw.splitlines(),1):
                pos=line.find(query)
                while pos>=0:
                    loc=dict(document_id=d["key"],text=line,column=pos+1)
                    if s:
                        loc.update(fragment_id=s["fragment_id"],start_line=s["start_line"]+n-1,
                                   end_line=s["start_line"]+n-1)
                    else:
                        loc["structure_line"]=n
                    out.append(loc)
                    pos=line.find(query,pos+1)
    return out


def search(method,level,query,folder,document_id,cursor,size,complete):
    if level not in ("L1","L2") or not query.strip() or cursor<0 or not 1<=size<=30:
        raise ValueError("Bad query")
    if method=="grep":
        return page(literal(load(ws),query,level,folder,document_id),cursor,size)
    filters=[{"term":{"level":level}}]
    for name,val in [("category",folder),("document_id",document_id)]:
        if val:
            filters.append({"term":{name:val}})
    q={"bool":{"filter":filters}}
    if method=="fulltext":
        q["bool"]["must"]=[{"match":{"text":query}}]
    elif method=="vector" and not complete:
        q={"script_score":{"query":q,"script":{"source":"cosineSimilarity(params.v, 'vector') + 1.0",
                                               "params":{"v":embed([query])[0]}}}}
    else:
        raise ValueError("Method unavailable for this agent")
    # Offset is a logical position. Walk search_after pages to avoid the ES result-window cap.
    body={"track_total_hits":True,"query":q,"_source":["text","document_id","fragment_id","start_line",
          "end_line","current_path","title"],"sort":[{"key":"asc"}] if complete else [{"_score":"desc"},{"key":"asc"}]}
    remaining=cursor
    while True:
        body["size"]=min(remaining,500) if remaining else size
        data=es("POST","/_search",json=body)
        if data["timed_out"] or data["_shards"]["failed"]:
            raise RuntimeError("Incomplete search page")
        hits=data["hits"]["hits"]
        total=data["hits"]["total"]["value"]
        if not remaining or not hits:
            break
        remaining-=len(hits)
        body["search_after"]=hits[-1]["sort"]
    return dict(total=total,next=cursor+len(hits) if hits and cursor+len(hits)<total else None,
                items=[x["_source"] if complete else dict(**x["_source"],score=x["_score"]) for x in hits])


@mcp.tool()
def ranked(method:str,level:str,query:str,folder:str="",document_id:str="",cursor:int=0,size:int=3)->dict:
    """Ranked fulltext, literal grep or vector on L1 or L2."""
    return search(method,level,query,folder,document_id,cursor,size,False)


@mcp.tool()
def all_matches(method:str,level:str,query:str,folder:str="",document_id:str="",cursor:int=0,size:int=3)->dict:
    """Full enumeration in key order. Only fulltext and grep."""
    return search(method,level,query,folder,document_id,cursor,size,True)


@mcp.tool()
def level_counts()->dict:
    """Check the published index against the navigation manifest."""
    create()
    return {level:es("POST","/_count",json={"query":{"term":{"level":level}}})["count"] for level in ["L1","L2"]}


if __name__=="__main__":
    mcp.run(transport="stdio")
