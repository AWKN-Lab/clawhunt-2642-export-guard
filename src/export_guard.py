"""Export pre-checks and file export for SAI proposals.

Fictional sample for ClawHunt #2642 (S5-SAI-042). All data is fictional.
No outbound channel exists in this module: export only writes a file.

Reference binding (M1): the quote, the quote calculation and the benefit
records are accepted only when their IDs match the IDs the proposal
itself cites (proposal.quote_id, quote_calc.quote_id, proposal.benefit_ids).
A mismatched or missing reference is refused, never silently substituted.

Amount comparison (M2): every amount_cents must be a real integer (bool,
float and str are refused, never coerced with int()); the chapter 7 table
is compared line by line against the quote document's own calc record.

Missing amount source (M14): a missing calc record, a missing or empty
quote.calc, an empty/blank/non-string quote_id, or an illegal benefit_ids
entry is refused with 422, never passed through. An empty ID binds to
nothing, not even to another empty ID.

Missing benefit reference (M18): benefit_ids absent from the proposal or
explicitly null is refused with benefit_id_invalid, never treated as "no
benefits cited". Only an explicit empty list [] means no benefit is
referenced and skips reference validation.

Real footers (M3): the PDF footer lives in its own content stream object,
drawn at the bottom of the page, separate from the body stream; the DOCX
footer lives in word/footer1.xml, referenced from the section properties.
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
REASON_QUOTE_MISMATCH = "quote_mismatch"
REASON_BENEFIT_MISSING = "benefit_missing"
REASON_AMOUNT_NOT_INTEGER = "amount_not_integer"
REASON_AMOUNT_MISMATCH = "amount_mismatch"
REASON_QUOTE_CALC_MISSING = "quote_calc_missing"
REASON_BENEFIT_ID_INVALID = "benefit_id_invalid"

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


def _valid_ref_id(value) -> bool:
    """A reference ID binds only when it is a non-blank string.

    Empty, blank, or non-string IDs never bind — not even to another
    empty ID, so "" == "" must not pass a reference check.
    """
    return isinstance(value, str) and bool(value.strip())


def validate_amount_cents(value) -> int:
    """Amounts must already be integers; never coerce with int().

    bool is a subclass of int, so the check is on the exact type: True,
    120000.5 and "120000" are all refused.
    """
    if type(value) is not int:
        raise ExportError(422, "AMOUNT_INVALID", [REASON_AMOUNT_NOT_INTEGER])
    return value


def _calc_lines(calc: dict) -> list:
    """(item, amount_cents) pairs; validates every amount is an integer."""
    lines = []
    for line in calc.get("lines", []):
        lines.append((line["item"], validate_amount_cents(line["amount_cents"])))
    return lines


def compare_quote_calc(quote_calc: dict, quote: dict) -> list:
    """Bind the calculation to the quote document and compare amounts.

    Returns failing reason codes (empty when everything matches):
    - quote_calc_missing: the calc record itself is missing, or the
      quote document carries no usable calc (missing, not a record,
      or without lines) — there is no amount source to compare against.
    - quote_mismatch: a quote_id is empty, blank, or not a string, or
      the calc's quote_id is not the quote's quote_id.
    - amount_not_integer: any amount in either record is not an integer.
    - amount_mismatch: the calc lines differ from the quote's own calc.

    A missing amount source is refused here, never passed through:
    returning early with no reasons would let an unchecked export out.
    """
    reasons = []
    if quote_calc is None or not isinstance(quote_calc, dict):
        return [REASON_QUOTE_CALC_MISSING]
    if quote is None or not isinstance(quote, dict):
        return [REASON_QUOTE_MISMATCH]
    if not _valid_ref_id(quote_calc.get("quote_id")) or not _valid_ref_id(quote.get("quote_id")):
        return [REASON_QUOTE_MISMATCH]
    if quote_calc.get("quote_id") != quote.get("quote_id"):
        return [REASON_QUOTE_MISMATCH]
    source_calc = quote.get("calc")
    if not isinstance(source_calc, dict) or not source_calc.get("lines"):
        return [REASON_QUOTE_CALC_MISSING]
    try:
        calc_lines = _calc_lines(quote_calc)
        source_lines = _calc_lines(source_calc)
    except ExportError as exc:
        return list(exc.reasons)
    if calc_lines != source_lines:
        reasons.append(REASON_AMOUNT_MISMATCH)
    return reasons


def pre_export_checks(proposal: dict, quote: dict, benefits: list,
                      quote_calc: dict = None) -> list:
    """Run every pre-export check; return the list of failing reason codes.

    Reference binding: the quote must be the quote the proposal cites
    (proposal.quote_id == quote.quote_id, both non-blank strings); the
    calc is always checked — a missing calc record is refused with
    quote_calc_missing, it is not skipped; benefit_ids must be present
    and a list (M18: absent or null is refused with benefit_id_invalid;
    only an explicit empty list means no benefit is referenced); every
    benefit_id the proposal cites must be a non-blank string with a
    record, and that record must be published.
    """
    reasons = []
    if unchecked_claims(proposal):
        reasons.append(REASON_CLAIMS_UNCHECKED)
    if missing_human_sections(proposal):
        reasons.append(REASON_HUMAN_SECTION_MISSING)
    if quote is None:
        reasons.append(REASON_QUOTE_VOIDED)
    elif not _valid_ref_id(proposal.get("quote_id")) or not _valid_ref_id(quote.get("quote_id")):
        reasons.append(REASON_QUOTE_MISMATCH)
    elif quote.get("quote_id") != proposal.get("quote_id"):
        reasons.append(REASON_QUOTE_MISMATCH)
    elif quote.get("status") != "approved" or quote.get("voided", False):
        reasons.append(REASON_QUOTE_VOIDED)
    if quote_calc is None:
        if REASON_QUOTE_CALC_MISSING not in reasons:
            reasons.append(REASON_QUOTE_CALC_MISSING)
    elif quote is not None:
        for reason in compare_quote_calc(quote_calc, quote):
            if reason not in reasons:
                reasons.append(reason)
    cited = proposal.get("benefit_ids")
    if "benefit_ids" not in proposal or cited is None:
        # M18: a missing field or an explicit null is not "no benefits
        # cited" — it is a missing reference and is refused. Only an
        # explicit empty list [] skips reference validation.
        reasons.append(REASON_BENEFIT_ID_INVALID)
    elif isinstance(cited, list):
        if any(not _valid_ref_id(entry) for entry in cited):
            if REASON_BENEFIT_ID_INVALID not in reasons:
                reasons.append(REASON_BENEFIT_ID_INVALID)
        by_id = {b.get("benefit_id"): b for b in (benefits or [])}
        for benefit_id in cited:
            if not _valid_ref_id(benefit_id):
                continue
            record = by_id.get(benefit_id)
            if record is None:
                if REASON_BENEFIT_MISSING not in reasons:
                    reasons.append(REASON_BENEFIT_MISSING)
            elif record.get("status") != "published":
                if REASON_BENEFIT_UNPUBLISHED not in reasons:
                    reasons.append(REASON_BENEFIT_UNPUBLISHED)
    else:
        reasons.append(REASON_BENEFIT_ID_INVALID)
    return reasons


def build_quote_table(quote_calc: dict) -> list:
    """Chapter 7 pricing table, filled from the approved sai_quote_calc."""
    rows = []
    for line in quote_calc.get("lines", []):
        rows.append({
            "item": line["item"],
            "amount_cents": validate_amount_cents(line["amount_cents"]),
            "source": "sai_quote_calc",
        })
    return rows


def quote_total_cents(quote_calc: dict) -> int:
    return sum(validate_amount_cents(line["amount_cents"])
               for line in quote_calc.get("lines", []))


def _footer_line(proposal_no: str, exported_at: str) -> str:
    return "proposal_no: %s | exported_at: %s" % (proposal_no, exported_at)


def _pdf_text_ops(lines: list, y_start: int) -> bytes:
    stream_parts = []
    y = y_start
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_parts.append("BT /F1 11 Tf 40 %d Td (%s) Tj ET" % (y, safe))
        y -= 16
    return "\n".join(stream_parts).encode("utf-8")


def _pdf_stream_object(stream: bytes) -> bytes:
    return b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"


def build_pdf(lines: list, proposal_no: str, exported_at: str) -> bytes:
    """Minimal single-page PDF with a real footer.

    The body and the footer are two separate content-stream objects:
    object 5 carries the body text, object 6 carries only the footer line,
    drawn at y=40 near the bottom of the page. The footer is not a body
    line; removing object 6 removes the footer and nothing else.
    """
    body_stream = _pdf_text_ops(list(lines), 800)
    footer_stream = _pdf_text_ops([_footer_line(proposal_no, exported_at)], 40)
    objects = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents [5 0 R 6 0 R] >>"
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(_pdf_stream_object(body_stream))
    objects.append(_pdf_stream_object(footer_stream))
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
    """Minimal .docx with a real footer part (word/footer1.xml).

    The footer text lives only in word/footer1.xml, referenced from the
    section properties via a footerReference; word/document.xml carries
    the body text and no footer text.
    """
    paras = list(lines)
    body = "".join(
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % xml_escape(p) for p in paras
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<w:body>%s"
        '<w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
        '<w:pgSz w:w="12240" w:h="15840"/></w:sectPr>'
        "</w:body></w:document>" % body
    )
    footer = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:p><w:r><w:t>%s</w:t></w:r></w:p></w:ftr>"
        % xml_escape(_footer_line(proposal_no, exported_at))
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", document_rels)
        zf.writestr("word/document.xml", document)
        zf.writestr("word/footer1.xml", footer)
    return buf.getvalue()


def export_proposal(proposal: dict, quote: dict, benefits: list,
                    quote_calc: dict, fmt: str = "pdf", now: str = None) -> dict:
    """Export an approved proposal after all pre-export checks pass.

    Returns {"status": 200, "format": fmt, "bytes": b"...", "log": record}.
    Raises ExportError(409 REVIEW_REQUIRED) or ExportError(422, reasons).
    """
    ensure_approved(proposal)
    reasons = pre_export_checks(proposal, quote, benefits, quote_calc)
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
