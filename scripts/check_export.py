"""Export check: export the fictional proposal and verify both footers
with independent parsers (PyPDF for the PDF footer stream, zipfile for
the DOCX footer part)."""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader

from src.export_guard import export_proposal

ROOT = Path(__file__).resolve().parent.parent
NOW = "2026-11-28T11:00:00+00:00"


def _pdf_streams(data: bytes) -> list:
    """Raw content-stream bodies, in object order."""
    import re
    return re.findall(rb"stream\n(.*?)endstream", data, re.DOTALL)


def main() -> int:
    proposal = json.loads((ROOT / "data" / "proposals.json").read_text())
    quote_doc = json.loads((ROOT / "data" / "quotes.json").read_text())
    benefits = json.loads((ROOT / "data" / "benefits.json").read_text())
    footer = "proposal_no: %s | exported_at: %s" % (proposal["proposal_no"], NOW)

    pdf = export_proposal(
        proposal, quote_doc, benefits, quote_doc["calc"],
        fmt="pdf", now=NOW,
    )
    assert pdf["status"] == 200
    text = PdfReader(io.BytesIO(pdf["bytes"])).pages[0].extract_text()
    assert footer in text, "PyPDF: PDF footer missing proposal_no/export time"
    assert text.strip().splitlines()[-1] == footer, "PyPDF: footer is not the last line"
    streams = _pdf_streams(pdf["bytes"])
    hits = [i for i, s in enumerate(streams) if footer.encode() in s]
    assert hits == [len(streams) - 1], "footer must live only in the last (footer) stream, got %s" % hits
    print("PDF footer (PyPDF, last line): %s" % footer)

    docx = export_proposal(
        proposal, quote_doc, benefits, quote_doc["calc"],
        fmt="docx", now=NOW,
    )
    assert docx["status"] == 200
    with zipfile.ZipFile(io.BytesIO(docx["bytes"])) as zf:
        names = zf.namelist()
        assert "word/footer1.xml" in names, "DOCX has no word/footer1.xml"
        footer_xml = zf.read("word/footer1.xml").decode("utf-8")
        document_xml = zf.read("word/document.xml").decode("utf-8")
    assert footer in footer_xml, "DOCX footer1.xml missing proposal_no/export time"
    assert footer not in document_xml, "footer text must not be in document.xml body"
    assert "footerReference" in document_xml, "document.xml has no footerReference"
    print("DOCX footer (word/footer1.xml): %s" % footer)
    print("PDF CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
