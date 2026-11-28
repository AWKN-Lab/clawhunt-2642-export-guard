"""Export check: export the fictional proposal and parse the PDF footer."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.export_guard import export_proposal
from src.pdfutil import parse_pdf_text

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    proposal = json.loads((ROOT / "data" / "proposals.json").read_text())
    quote_doc = json.loads((ROOT / "data" / "quotes.json").read_text())
    benefits = json.loads((ROOT / "data" / "benefits.json").read_text())
    result = export_proposal(
        proposal, quote_doc, benefits, quote_doc["calc"],
        fmt="pdf", now="2026-11-28T11:00:00+00:00",
    )
    assert result["status"] == 200
    text = parse_pdf_text(result["bytes"])
    assert "proposal_no: " + proposal["proposal_no"] in text, "PDF footer missing proposal_no"
    assert "exported_at: 2026-11-28T11:00:00+00:00" in text, "PDF footer missing export time"
    print("PDF footer: %s" % [line for line in text.splitlines() if "proposal_no" in line][0])
    print("PDF CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
