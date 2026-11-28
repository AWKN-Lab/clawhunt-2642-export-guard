"""Quote calculation stub for the SAI module (fictional sample).

In production the amounts come from the approved sai_quote_calc record.
This stub only shapes the same fields so the export code can run offline.
"""

from __future__ import annotations


def quote_calc_for(quote_id: str) -> dict:
    """Return the fictional quote calculation for the given quote id."""
    return {
        "quote_id": quote_id,
        "lines": [
            {"item": "membership_year_1", "amount_cents": 120000},
            {"item": "onboarding_service", "amount_cents": 30000},
            {"item": "resource_matching", "amount_cents": 45000},
        ],
    }
