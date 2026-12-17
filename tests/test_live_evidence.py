"""Independent checks on the archived Qwen run. No network or running services."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "evidence/live"
WS = LIVE / "workspace"


def load(name):
    return json.loads((LIVE/name).read_text(encoding="utf-8"))


def trace():
    return [json.loads(row) for row in (LIVE/"trace.jsonl").read_text(encoding="utf-8").splitlines()]


def test_graph_order_and_pairing():
    seen = set()
    active = None
    pending = {}
    errors = []
    turns = 0
    for e in trace():
        assert e["model"] == "qwen3.8-27b"
        if e["node"] == "user":
            assert active is None and not pending
            turns += 1
            active = e["run_id"]
            expected = "model"
        else:
            assert active and e["run_id"] == active
            assert e["node"] == expected
            if expected == "model":
                for c in e["tool_calls"]:
                    assert c["id"] and c["id"] not in seen
                    seen.add(c["id"])
                    pending[c["id"]] = c["name"]
                expected = "tools" if pending else "end"
            elif expected == "tools":
                assert pending.pop(e["tool_call_id"]) == e["name"]
                result = json.loads(e["content"])
                if not result["ok"]:
                    errors.append((turns, e["name"], result["error"]))
                expected = "tools" if pending else "model"
            else:
                active = None
    assert active is None and not pending
    assert turns == 8 and len(seen) == 51
    assert errors == [(8, "move", "FileExistsError")]


def test_all_originals_and_moves():
    sources = {}
    for batch in ("initial", "later"):
        folder = ROOT / "fixtures" / batch
        for f in folder.rglob("*"):
            if f.is_file():
                sources["input/" + f.relative_to(folder).as_posix()] = f.read_bytes()
    catalog = load("workspace/catalog.json")
    paths = {}
    for e in trace():
        if e.get("name") != "move":
            continue
        d = json.loads(e["content"])
        if not d["ok"]:
            continue
        key = d["document_id"]
        assert d["old_path"] == paths.get(key, d["original_path"])
        assert not (WS/d["old_path"]).exists()
        assert d["content_hash"] == catalog[key]["content_hash"]
        paths[key] = d["current_path"]
    assert paths == {k:d["current_path"] for k,d in catalog.items()}
    assert len(paths) == len(set(paths.values())) == len(sources) == 12
    assert {d["original_path"] for d in catalog.values()} == set(sources)
    for k,d in catalog.items():
        raw = sources[d["original_path"]]
        assert (WS/paths[k]).read_bytes() == raw
        assert hashlib.sha256(raw).hexdigest() == d["content_hash"]
        assert d["document_id"] == k
        if not raw:
            assert d["indexing_status"] == "empty" and d["reason"]
    assert not any(p.is_file() for p in (WS/"input").rglob("*"))


def test_index_history_and_provenance():
    catalog = load("workspace/catalog.json")
    ids = None
    for n in (4,5,6,8):
        search = load(f"search-{n}.json")
        rows = search["matches"]
        assert search["total"] == len(rows) == len({h["document_id"] for h in rows}) == 3
        current = {h["excerpt_id"] for h in rows}
        assert ids is None or current == ids
        ids = current
        for h in rows:
            d = catalog[h["document_id"]]
            assert d["indexing_status"] == "indexed"
            assert h["content_hash"] == d["content_hash"]
            expected = d["current_path"]
            if n < 6 and d["original_path"] == "input/a/notes.md":
                expected = "data/search/notes.md"
            assert h["current_path"] == expected
            assert h["category"] == Path(expected).parent.name
            lines = (WS/d["current_path"]).read_text(encoding="utf-8").splitlines()
            a,b = h["start_line"],h["end_line"]
            assert 1 <= a <= b <= len(lines)
            assert h["text"] == "\n".join(lines[a-1:b])
            key = f"{d['document_id']}:{d['content_hash']}:{a}:{b}"
            assert hashlib.sha256(key.encode()).hexdigest() == h["excerpt_id"]


def test_skill_selection_and_inspection():
    seen = []
    inspected = set()
    for e in trace():
        if e["node"] == "user":
            seen.append([])
        for c in e.get("tool_calls", []):
            if c["name"] == "load_skill":
                seen[-1].append(c["args"]["name"])
            if c["name"] == "read":
                inspected.add(c["args"]["path"])
            if c["name"] == "move" and c["args"]["source"].startswith("input/"):
                src = c["args"]["source"]
                assert src in inspected or src == "input/empty.txt"
    assert seen == [["organize_files"], [], [], ["index_excerpts"], [], [], [], []]
