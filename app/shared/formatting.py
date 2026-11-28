"""Shared formatting helpers (fictional sample).

This module is imported by the SAI export route, so the outbound guard
traces into it: any outbound-client reference added here must trip the
guard, exactly as if it had been added inside the SAI module itself.
It contains no outbound client, no send call, and no network access.
"""

from __future__ import annotations


def format_proposal_no(proposal_no: str) -> str:
    """Normalise a proposal number for display in the export route."""
    return str(proposal_no).strip()
