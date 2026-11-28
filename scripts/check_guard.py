"""Outbound-channel guard check (runs the guard twice, per AC3 evidence)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.guard import guard_check


def main() -> int:
    first = guard_check()
    second = guard_check()
    assert first == second, "guard results differ between the two runs"
    print("guard run 1: %d routes enumerated, %d violations"
          % (len(first["routes"]), len(first["violations"])))
    print("guard run 2: %d routes enumerated, %d violations"
          % (len(second["routes"]), len(second["violations"])))
    print("GUARD CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
