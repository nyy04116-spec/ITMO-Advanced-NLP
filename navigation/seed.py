"""Original English study cards. All numerical policies are synthetic exercises."""
from pathlib import Path
import json
from lab.files import digest
from harness.state import sha

ROOT=Path(__file__).resolve().parents[1]

# Title, design choice, failure mode. Section headings are part of the source.
CARDS={
"storage":[
("Snapshot retention","Save a durable copy of the conversation after each successful stage","Expired snapshots cannot restore older edits"),
("Write-ahead logging","Record the intended change before rewriting the main file","A missing log segment leaves a gap during replay"),
("Replica lag","Read a recent commit from the writer before trusting a replica","A delayed replica can expose stale state"),
("Object archives","Keep immutable payloads in a bucket and link them by digest","Deleting a shared object breaks its remaining references"),
("Relational checkpoints","Commit the state and its progress cursor in one database transaction","Long transactions can delay concurrent writers"),
("Incremental backups","Persist changed blocks between periodic full copies","One corrupt delta can invalidate later recovery points"),
("Lease renewal","Refresh the lease while a worker owns a record","An expired lease can let two workers attempt the same update"),
("Restore drills","Rebuild the saved conversation in a fresh process and compare its digest","An unchecked archive may conceal a damaged snapshot")],
"retrieval":[
("Exact phrase lookup","Preserve the order and positions of query terms","Reordered words can express the same meaning"),
("Dense retrieval","Map paraphrases to nearby points in an embedding space","Rare identifiers can be confused with unrelated codes"),
("BM25 ranking","Weight term frequency against document length","Synonyms can be missed when no words overlap"),
("Reciprocal rank fusion","Combine ranked lists using reciprocal positions","Low-ranked evidence may receive too little weight"),
("Passage boundaries","Split at section headings and keep source offsets","A definition may appear across two adjacent passages"),
("Reranking","Score a small candidate list with a cross encoder","The second pass cannot recover excluded candidates"),
("Literal scans","Enumerate every case-sensitive match and keep the line number","Punctuation differences can hide equivalent terms"),
("Query expansion","Add synonyms from a controlled vocabulary","Broad expansions can drift away from the intended meaning")],
"evaluation":[
("Recall measurement","Count relevant results against a complete relevance set","Unjudged results make the denominator uncertain"),
("Precision sampling","Judge a random sample of returned passages","Repeated sources may bias the sample"),
("Blind review","Hide system labels before asking raters to compare outputs","Raters can still recognize a distinctive format"),
("Annotation agreement","Resolve disagreements against a shared rubric","A shared bias can survive high agreement"),
("Evaluation leakage","Keep related questions together when splitting the dataset","Duplicates across splits inflate reported quality"),
("Citation audit","Check each claim against its referenced source lines","A correct page reference can still point to an unsupported inference"),
("Latency percentiles","Report the distribution of end-to-end response times","Averages can hide unusually slow requests"),
("Calibration","Group predictions by stated confidence and compare observed accuracy","Small groups yield unstable estimates")],
"orchestration":[
("Retry policy","Retry transient operations after a bounded delay","A repeated write can duplicate an external effect"),
("Worker recovery","Reopen unfinished work after the executor restarts","Recovered state may omit an uncommitted side effect"),
("Task cancellation","Check for a stop signal before the next action","An in-flight request can finish after cancellation"),
("Schedule overlap","Skip a period when the previous job is still active","Skipped windows may leave gaps in a time series"),
("Progress heartbeat","Publish the last completed range during slow work","Lost heartbeats can trigger unnecessary retries"),
("Work queues","Separate task submission from worker execution","A large backlog can delay urgent tasks"),
("Child budgets","Deduct delegated work from the parent allowance","Independent counters can overspend a shared limit"),
("Idempotent publication","Use a stable run identifier as the output key","Changing the key during a retry can create two reports")]
}
LATER=[("Bilingual retrieval","Align translations in a shared semantic space","False cognates can distort similarity"),
       ("Workflow replay","Replay recorded decisions in order","Changing historic decisions can break reproducibility")]


def document(code,fields,storage=False):
    title,method,risk=fields
    n=int(code.split("-")[-1])
    limit=8+3*n
    tag=f"LIMIT-R{n:02d}" if storage else f"CHECK-{code}"
    return "\n".join([
        f"# {title} ({code})",f"{method}.",
        "## Scenario",f"The {title.lower()} exercise compares a standard run and a deliberately interrupted run.",
        "## Procedure",f"{method}. Keep both records and compare their identifiers.",
        "## Policy",f"Policy {code} allows {limit} minutes for the {title.lower()} exercise.",
        "## Verification",f"Run {n+2} independent trials. Report any disagreement separately from a timeout.",
        "## Limitation",f"{tag} — {risk}."
    ])+"\n"


def write(folder):
    folder.mkdir(parents=True,exist_ok=True)
    for n in range(8):
        for j,(topic,group) in enumerate(CARDS.items()):
            code=["ST","IR","EV","WF"][j]+f"-{n+1:02d}"
            (folder/f"card-{4*n+j+1:02d}.md").write_bytes(document(code,group[n],j==0).encode())
    extra=folder.parent/"later"
    extra.mkdir(exist_ok=True)
    for n,item in enumerate(LATER,1):
        (extra/f"extra-{n}.md").write_bytes(document(f"NEW-{n:02d}",item).encode())


def restore(ws):
    """Carry over the verified Lab 1 catalog, stable IDs and original bytes."""
    base=ROOT/"evidence/live/workspace"
    if ws.catalog.exists():
        return
    docs=json.loads((base/"catalog.json").read_text(encoding="utf8"))
    for d in docs.values():
        f=ws.path(d["current_path"])
        f.parent.mkdir(parents=True,exist_ok=True)
        src=base/d["current_path"]
        if not f.exists():
            f.write_bytes(src.read_bytes())
        if digest(f)!=d["content_hash"]:
            raise ValueError("Lab 1 source mismatch")
        d["lab1_status"]=d["indexing_status"]
        if d["indexing_status"]!="empty":
            d["indexing_status"]="unindexed"
    ws.save(docs)


if __name__=="__main__":
    write(ROOT/"fixtures/lab3/initial")
