"""Mutation self-proof for the #2642 export guard (8 mutations).

Each mutation breaks one production check in a throwaway copy of the repo
and runs the test that must catch it. A mutation counts as caught only
when that test FAILS on the mutated copy. All 8 must be caught.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MUTATIONS = [
    ("M1", "src/export_guard.py",
     'if proposal.get("status") != "approved":',
     'if False:  # MUTATED: approval gate removed',
     "tests/test_export_guard.py::test_ac1_draft_export_returns_409"),
    ("M2", "src/export_guard.py",
     'if quote is None or quote.get("status") != "approved" or quote.get("voided", False):',
     'if False:  # MUTATED: quote void check removed',
     "tests/test_export_guard.py::test_ac2_voided_quote_returns_422_quote_voided"),
    ("M3", "src/guard.py",
     "if token in line:",
     "if False:  # MUTATED: outbound scan disabled",
     "tests/test_guard.py::test_ac3_guard_fails_on_sms_reference"),
    ("M4", "src/export_guard.py",
     '"proposal_no: %s | exported_at: %s" % (proposal_no, exported_at)',
     '"exported_at: %s" % exported_at  # MUTATED: footer lost proposal_no',
     "tests/test_export_guard.py::test_ac4_pdf_footer_contains_proposal_no"),
    ("M5", "src/export_guard.py",
     '"proposal_no: %s | exported_at: %s" % (proposal_no, exported_at)',
     '"proposal_no: %s" % proposal_no  # MUTATED: footer lost export time',
     "tests/test_export_guard.py::test_ac4_pdf_footer_contains_export_time"),
    ("M6", "src/export_guard.py",
     "if unchecked_claims(proposal):",
     "if False:  # MUTATED: claims check removed",
     "tests/test_export_guard.py::test_ac2_claims_unchecked_returns_422"),
    ("M7", "src/export_guard.py",
     'if benefit.get("status") != "published":',
     "if False:  # MUTATED: benefit check removed",
     "tests/test_export_guard.py::test_ac2_benefit_unpublished_returns_422"),
    ("M8", "src/export_guard.py",
     "if missing_human_sections(proposal):",
     "if False:  # MUTATED: human section check removed",
     "tests/test_export_guard.py::test_ac2_human_section_missing_returns_422"),
]

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", ".tmp-pip"}


def main() -> int:
    caught = 0
    for name, rel, old, new, node in MUTATIONS:
        tmp = Path(tempfile.mkdtemp(prefix="sai-mutation-"))
        try:
            for item in ROOT.iterdir():
                if item.name in SKIP_DIRS:
                    continue
                if item.is_dir():
                    shutil.copytree(item, tmp / item.name)
                else:
                    shutil.copy2(item, tmp / item.name)
            target = tmp / rel
            text = target.read_text()
            assert old in text, "%s: pattern not found in %s" % (name, rel)
            target.write_text(text.replace(old, new, 1))
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", node, "-q"],
                cwd=tmp, capture_output=True, text=True, timeout=300,
            )
            if proc.returncode != 0:
                caught += 1
                print("%s caught: %s failed as expected on mutated copy" % (name, node))
            else:
                print("%s MISSED: %s still passed on mutated copy" % (name, node))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("MUTATION CHECK: %s (%d/%d caught)"
          % ("PASS" if caught == len(MUTATIONS) else "FAIL", caught, len(MUTATIONS)))
    return 0 if caught == len(MUTATIONS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
