"""SAI proposal export route (fictional sample).

Only a file export exists here. There is no mail, SMS, WeChat, or
mini-program message entry point in this module by design.
"""

from __future__ import annotations

from app.shared.formatting import format_proposal_no
from src.export_guard import ExportError, export_proposal

# Route registry for the guard enumerator (no framework dependency).
ROUTES = ["POST /api/sai/proposals/{id}/export?format=docx|pdf"]


def export_endpoint(proposal: dict, quote: dict, benefits: list,
                    quote_calc: dict, fmt: str = "pdf", now: str = None) -> dict:
    """POST /api/sai/proposals/{id}/export — approved-only file export."""
    proposal = dict(proposal)
    proposal["proposal_no"] = format_proposal_no(proposal.get("proposal_no", ""))
    try:
        return export_proposal(proposal, quote, benefits, quote_calc, fmt, now)
    except ExportError as exc:
        return {"status": exc.status, "code": exc.code, "reasons": exc.reasons}
