"""Export pre-checks and file export for SAI proposals.

Fictional sample for ClawHunt #2642 (S5-SAI-042). All data is fictional.
No outbound channel exists in this module: export only writes a file.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape

REASON_CLAIMS_UNCHECKED = "claims_unchecked"
REASON_HUMAN_SECTION_MISSING = "human_section_missing"
REASON_QUOTE_VOIDED = "quote_voided"
REASON_BENEFIT_UNPUBLISHED = "benefit_unpublished"

REQUIRED_HUMAN_SECTIONS = ["executive_summary", "client_background", "service_plan"]

EXPORT_LOG: list = []


class ExportError(Exception):
    """Export refusal carrying an HTTP-style status and a reason code."""

    def __init__(self, status: int, code: str, reasons=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.reasons = list(reasons or [])


def ensure_approved(proposal: dict) -> bool:
    """Precondition: only an approved proposal may be exported."""
    if proposal.get("status") != "approved":
        raise ExportError(409, "REVIEW_REQUIRED")
    return True


def unchecked_claims(proposal: dict) -> list:
    """AI chapters whose claims_needing_check are not all verified."""
    out = []
    for chapter in proposal.get("ai_chapters", []):
        for claim in chapter.get("claims_needing_check", []):
            if not claim.get("verified", False):
                out.append(claim.get("id", "?"))
    return out


def missing_human_sections(proposal: dict) -> list:
    filled = proposal.get("human_sections", {})
    return [s for s in REQUIRED_HUMAN_SECTIONS if not str(filled.get(s, "")).strip()]


def pre_export_checks(proposal: dict, quote: dict, benefits: list) -> list:
    """Run every pre-export check; return the list of failing reason codes."""
    reasons = []
    if unchecked_claims(proposal):
        reasons.append(REASON_CLAIMS_UNCHECKED)
    if missing_human_sections(proposal):
        reasons.append(REASON_HUMAN_SECTION_MISSING)
    if quote is None or quote.get("status") != "approved" or quote.get("voided", False):
        reasons.append(REASON_QUOTE_VOIDED)
    for benefit in benefits:
        if benefit.get("status") != "published":
            reasons.append(REASON_BENEFIT_UNPUBLISHED)
            break
    return reasons


def build_quote_table(quote_calc: dict) -> list:
    """Chapter 7 pricing table, filled from the approved sai_quote_calc."""
    rows = []
    for line in quote_calc.get("lines", []):
        rows.append({
            "item": line["item"],
            "amount_cents": int(line["amount_cents"]),
            "source": "sai_quote_calc",
        })
    return rows


def quote_total_cents(quote_calc: dict) -> int:
    return sum(int(line["amount_cents"]) for line in quote_calc.get("lines", []))


def _footer_line(proposal_no: str, exported_at: str) -> str:
    return "proposal_no: %s | exported_at: %s" % (proposal_no, exported_at)


def build_pdf(lines: list, proposal_no: str, exported_at: str) -> bytes:
    """Minimal single-page PDF; footer carries proposal_no and export time."""
    body_lines = list(lines) + ["", _footer_line(proposal_no, exported_at)]
    stream_parts = []
    y = 800
    for line in body_lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_parts.append("BT /F1 11 Tf 40 %d Td (%s) Tj ET" % (y, safe))
        y -= 16
    stream = "\n".join(stream_parts).encode("utf-8")
    objects = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    )
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(("%d 0 obj\n" % i).encode())
        out.write(obj)
        out.write(b"\nendobj\n")
    xref_pos = out.tell()
    out.write(("xref\n0 %d\n" % (len(objects) + 1)).encode())
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(("%010d 00000 n \n" % off).encode())
    out.write(
        ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
         % (len(objects) + 1, xref_pos)).encode()
    )
    return out.getvalue()


def build_docx(lines: list, proposal_no: str, exported_at: str) -> bytes:
    """Minimal .docx; footer paragraph carries proposal_no and export time."""
    paras = list(lines) + [_footer_line(proposal_no, exported_at)]
    body = "".join(
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % xml_escape(p) for p in paras
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>%s</w:body></w:document>" % body
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)
    return buf.getvalue()


def export_proposal(proposal: dict, quote: dict, benefits: list,
                    quote_calc: dict, fmt: str = "pdf", now: str = None) -> dict:
    """Export an approved proposal after all pre-export checks pass.

    Returns {"status": 200, "format": fmt, "bytes": b"...", "log": record}.
    Raises ExportError(409 REVIEW_REQUIRED) or ExportError(422, reasons).
    """
    ensure_approved(proposal)
    reasons = pre_export_checks(proposal, quote, benefits)
    if reasons:
        raise ExportError(422, "PRE_EXPORT_CHECK_FAILED", reasons)
    if fmt not in ("pdf", "docx"):
        raise ExportError(400, "UNSUPPORTED_FORMAT")
    exported_at = now or datetime.now(timezone.utc).isoformat()
    proposal_no = proposal["proposal_no"]
    table = build_quote_table(quote_calc)
    lines = [
        "Proposal %s" % proposal_no,
        "Chapter 7 pricing (from sai_quote_calc):",
    ]
    for row in table:
        lines.append("- %s: %d cents" % (row["item"], row["amount_cents"]))
    lines.append("Total: %d cents" % quote_total_cents(quote_calc))
    if fmt == "pdf":
        payload = build_pdf(lines, proposal_no, exported_at)
    else:
        payload = build_docx(lines, proposal_no, exported_at)
    record = {
        "proposal_no": proposal_no,
        "format": fmt,
        "exported_at": exported_at,
        "status": "exported",
    }
    EXPORT_LOG.append(record)
    return {"status": 200, "format": fmt, "bytes": payload, "log": record}
