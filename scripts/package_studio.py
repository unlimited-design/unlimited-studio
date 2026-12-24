"""Package the source files for Unlimited Studio and its compatible Unlimited Motion engine."""
import argparse
import json
from pathlib import Path
import sys
import tarfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from studio_app import ENGINE, require_engine


def inputs():
    require_engine()
    sources = json.loads((root / "scripts/sources.json").read_text())
    for name, base in (("unlimited-motion", ENGINE), ("unlimited-studio", root)):
        for rel in sources[name]:
            path = base / rel
            if (not path.is_file() or path.resolve() != path or not path.is_relative_to(base)
                    or ".." in path.parts or Path(rel).is_absolute()
                    or any(p.startswith(".") and p != ".env.example" for p in Path(rel).parts)):
                raise ValueError(f"Missing or invalid source package input: {name}/{rel}")
            yield path, f"{name}/{rel}"


def build(target):
    files = list(inputs())
    with tarfile.open(target, "x:gz") as archive:
        for path, name in files:
            entry = archive.gettarinfo(str(path), name)
            entry.uid = entry.gid = 0
            entry.uname = entry.gname = ""
            entry.mode = 0o755 if entry.mode & 0o111 else 0o644
            with path.open("rb") as stream:
                archive.addfile(entry, stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate both source trees without writing an archive")
    mode.add_argument("target", nargs="?", help="path for a new .tar.gz source archive")
    args = parser.parse_args()
    if args.check:
        print(f"Motion v1 · {len(list(inputs()))} source package inputs verified")
    else:
        build(args.target)
