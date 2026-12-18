"""Workspace contracts shared by the client and the read-only MCP source reader."""
import hashlib
import json
import shutil
import uuid
from pathlib import Path, PureWindowsPath

LIMIT = 20 * 1024


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.catalog = self.path("catalog.json")

    def path(self, name):
        w = PureWindowsPath(name)
        if (not name or w.anchor or ".." in w.parts or ":" in name or
                any(x.endswith((" ", ".")) or PureWindowsPath(x).is_reserved() for x in w.parts)):
            raise ValueError("Unsafe path")
        p = self.root
        for part in w.parts:
            p = p / part
            if p.is_symlink() or p.is_junction():
                raise ValueError("Linked paths are not allowed")
        p = p.resolve()
        if not p.is_relative_to(self.root) or (p.is_file() and p.stat().st_nlink > 1):
            raise ValueError("Outside workspace or linked file")
        return p

    def rel(self, p):
        return p.relative_to(self.root).as_posix()

    def documents(self):
        if not self.catalog.exists():
            return {}
        return json.loads(self.catalog.read_text(encoding="utf-8"))

    def save(self, docs):
        temp = self.path("catalog-" + uuid.uuid4().hex + ".tmp")
        temp.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.catalog)

    def status(self, doc_id, value):
        docs = self.documents()
        docs[doc_id]["indexing_status"] = value
        self.save(docs)

    def source(self, doc_id):
        d = self.documents()[doc_id]
        p = self.path(d["current_path"])
        if digest(p) != d["content_hash"]:
            raise ValueError("Source changed")
        # Source verification runs inside the server. The agent receives only a range.
        return d, p.read_text(encoding="utf-8").splitlines()

    def read(self, path):
        p = self.path(path)
        if p.stat().st_size > LIMIT and p != self.catalog:
            raise ValueError("Only small text files supported")
        return p.read_text(encoding="utf-8")

    def listing(self, path):
        items = []
        for p in sorted(self.path(path).iterdir(), key=lambda x: x.name):
            self.path(self.rel(p))
            items.append(dict(name=p.name, type="file" if p.is_file() else "dir",
                              size=p.stat().st_size if p.is_file() else None))
            if len(items) > 100:
                break
        return dict(entries=items[:100], truncated=len(items) > 100)

    def grep(self, pattern, path, recursive, max_matches):
        if not pattern or not 1 <= max_matches <= 100:
            raise ValueError("Need a literal and 1..100 matches")
        found = []

        def walk(p):
            self.path(self.rel(p))
            if p.is_file():
                yield p
            else:
                for child in sorted(p.iterdir()):
                    if recursive or child.is_file():
                        yield from walk(child)

        for p in walk(self.path(path)):
            for i, line in enumerate(self.read(self.rel(p)).splitlines(), 1):
                if pattern in line:
                    if len(found) >= max_matches:
                        return dict(matches=found, truncated=True)
                    found.append(dict(path=self.rel(p), line=i, text=line[:1024],
                                      line_truncated=len(line) > 1024))
        return dict(matches=found, truncated=False)

    def write(self, path, content, mode):
        p = self.path(path)
        if p == self.catalog or any(self.path(x["current_path"]) == p for x in self.documents().values()):
            raise ValueError("Catalog and managed originals are protected")
        if mode not in ("append", "overwrite"):
            raise ValueError("Invalid mode")
        raw = content.encode()
        if len(raw) + (p.stat().st_size if mode == "append" and p.exists() else 0) > LIMIT:
            raise ValueError("File too large")
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("ab" if mode == "append" else "wb") as f:
            f.write(raw)
        return dict(path=self.rel(p), size=p.stat().st_size)

    def move(self, source, destination):
        a, b = self.path(source), self.path(destination)
        if (not a.is_file() or not any(a.is_relative_to(self.root / x) for x in ["input", "data"])
                or not b.is_relative_to(self.root / "data") or b == self.root / "data"):
            raise ValueError("Move input or data files into data only")
        if b.exists():
            raise FileExistsError("Destination exists. Choose another name.")
        if a.stat().st_size > getattr(self, "move_limit", LIMIT):
            raise ValueError("File exceeds move limit")
        text = a.read_text(encoding="utf8")
        docs = self.documents()
        old = next((d for d in docs.values() if self.path(d["current_path"]) == a), None)
        d = dict(old) if old else dict(document_id=str(uuid.uuid4()), original_path=self.rel(a),
                                       content_hash=digest(a), indexing_status="unindexed")
        if digest(a) != d["content_hash"]:
            raise ValueError("Source changed")
        title = next((s.strip().lstrip("# ") for s in text.splitlines() if s.strip()), a.stem)
        d.update(current_path=self.rel(b), category=b.parent.name, title=title[:120])
        if not text.strip():
            d.update(indexing_status="empty", reason="No nonempty source text")
        if d["indexing_status"] in ("indexed", "pending_sync", "error"):
            d["indexing_status"] = "pending_sync"
        b.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation prevents even a concurrent name collision from clobbering a file.
        with b.open("xb") as dst, a.open("rb") as src:
            shutil.copyfileobj(src, dst)
        if digest(b) != d["content_hash"]:
            b.unlink()
            raise OSError("Copy verification failed")
        try:
            a.unlink()
        except OSError:
            b.unlink()
            raise
        docs[d["document_id"]] = d
        try:
            self.save(docs)
        except Exception:
            b.rename(a)
            raise
        return dict(old_path=self.rel(a), **d)
