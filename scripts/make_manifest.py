"""Generate or verify MANIFEST (sha256 of every repo file except itself)."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", ".tmp-pip"}
MANIFEST = ROOT / "MANIFEST"


def collect() -> dict:
    files = {}
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = str(path.relative_to(ROOT))
        if rel == "MANIFEST":
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        files[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def main() -> int:
    check = "--check" in sys.argv
    files = collect()
    if check:
        recorded = {}
        for line in MANIFEST.read_text().splitlines():
            if not line.strip():
                continue
            digest, rel = line.split(None, 1)
            recorded[rel] = digest
        missing = [r for r in files if r not in recorded]
        mismatch = [r for r in files if r in recorded and recorded[r] != files[r]]
        extra = [r for r in recorded if r not in files]
        if missing or mismatch or extra:
            print("MANIFEST CHECK: FAIL missing=%s mismatch=%s extra=%s"
                  % (missing, mismatch, extra))
            return 1
        print("MANIFEST CHECK: PASS (%d files)" % len(files))
        return 0
    MANIFEST.write_text("".join("%s  %s\n" % (d, r) for r, d in files.items()))
    print("wrote MANIFEST (%d files)" % len(files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
