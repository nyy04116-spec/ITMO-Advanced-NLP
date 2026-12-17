from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def seed(root, batch="initial"):
    for source in sorted((FIXTURES / batch).rglob("*")):
        if source.is_file():
            target = root / "input" / source.relative_to(FIXTURES / batch)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(source.read_bytes())
    (root / "data").mkdir(exist_ok=True)


if __name__ == "__main__":
    import sys
    root = Path("workspace")
    if sys.argv[1:] == ["--add"]:
        if not (root / "data").is_dir():
            raise SystemExit("Prepare initial workspace first.")
        seed(root, "later")
    elif root.exists():
        raise SystemExit("Workspace already exists. Reuse it or choose a clean checkout.")
    else:
        seed(root)
