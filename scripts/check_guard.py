"""Outbound-channel guard check (runs the guard twice, per AC3 evidence)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.guard import GuardError, guard_check


def main() -> int:
    try:
        first = guard_check()
        second = guard_check()
    except (AssertionError, GuardError) as exc:
        print("GUARD CHECK: FAIL: %s" % exc)
        return 1
    assert first == second, "guard results differ between the two runs"
    print("guard run 1: %d routes enumerated, %d violations, %d files scanned"
          % (len(first["routes"]), len(first["violations"]), len(first["scanned_files"])))
    print("guard run 2: %d routes enumerated, %d violations, %d files scanned"
          % (len(second["routes"]), len(second["violations"]), len(second["scanned_files"])))
    print("scanned files: %s" % ", ".join(first["scanned_files"]))
    print("GUARD CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
