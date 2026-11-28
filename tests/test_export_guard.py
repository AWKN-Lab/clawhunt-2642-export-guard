"""Tests for the SAI proposal export pre-checks (ClawHunt #2642, S5-SAI-042)."""

import copy
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from src.export_guard import (
    EXPORT_LOG,
    ExportError,
    build_quote_table,
    ensure_approved,
    export_proposal,
    pre_export_checks,
    quote_total_cents,
)
from src.pdfutil import parse_pdf_text

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = "2026-11-28T11:00:00+00:00"


@pytest.fixture
def fixtures():
    proposal = json.loads((DATA / "proposals.json").read_text())
    quote_doc = json.loads((DATA / "quotes.json").read_text())
    benefits = json.loads((DATA / "benefits.json").read_text())
    return proposal, quote_doc, quote_doc["calc"], benefits


@pytest.fixture(autouse=True)
def _clear_log():
    EXPORT_LOG.clear()
    yield
    EXPORT_LOG.clear()


def _export(proposal, quote_doc, calc, benefits, fmt="pdf"):
    return export_proposal(proposal, quote_doc, benefits, calc, fmt, now=NOW)


# ---- AC1: unapproved export returns 409 REVIEW_REQUIRED ----

def test_ac1_draft_export_returns_409(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["status"] = "draft"
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 409
    assert excinfo.value.code == "REVIEW_REQUIRED"


def test_ac1_pending_review_returns_409(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["status"] = "pending_review"
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 409


def test_ac1_rejected_returns_409(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["status"] = "rejected"
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 409


def test_ac1_approved_passes_approval_gate(fixtures):
    proposal, *_ = fixtures
    assert ensure_approved(proposal) is True


def test_ac1_409_code_is_review_required(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["status"] = "draft"
    with pytest.raises(ExportError) as excinfo:
        ensure_approved(proposal)
    assert excinfo.value.code == "REVIEW_REQUIRED"


# ---- AC2: voided quote export returns 422 with quote_voided ----

def test_ac2_voided_quote_returns_422_quote_voided(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    quote_doc = copy.deepcopy(quote_doc)
    quote_doc["voided"] = True
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert "quote_voided" in excinfo.value.reasons


def test_ac2_unapproved_quote_status_returns_422(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    quote_doc = copy.deepcopy(quote_doc)
    quote_doc["status"] = "draft"
    quote_doc["voided"] = False
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert "quote_voided" in excinfo.value.reasons


def test_ac2_approved_quote_passes(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    assert pre_export_checks(proposal, quote_doc, benefits) == []


def test_ac2_claims_unchecked_returns_422(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["ai_chapters"][0]["claims_needing_check"][0]["verified"] = False
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert "claims_unchecked" in excinfo.value.reasons


def test_ac2_human_section_missing_returns_422(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    del proposal["human_sections"]["service_plan"]
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert "human_section_missing" in excinfo.value.reasons


def test_ac2_benefit_unpublished_returns_422(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    benefits = copy.deepcopy(benefits)
    benefits[1]["status"] = "draft"
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert "benefit_unpublished" in excinfo.value.reasons


def test_ac2_all_failures_listed_together(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["ai_chapters"][0]["claims_needing_check"][0]["verified"] = False
    del proposal["human_sections"]["executive_summary"]
    quote_doc = copy.deepcopy(quote_doc)
    quote_doc["voided"] = True
    benefits = copy.deepcopy(benefits)
    benefits[0]["status"] = "archived"
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits)
    assert excinfo.value.status == 422
    assert set(excinfo.value.reasons) == {
        "claims_unchecked", "human_section_missing",
        "quote_voided", "benefit_unpublished",
    }


def test_ac2_all_checks_pass_exports_200(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    result = _export(proposal, quote_doc, calc, benefits)
    assert result["status"] == 200


# ---- AC4: exported PDF footer carries proposal_no and export time ----

def test_ac4_pdf_footer_contains_proposal_no(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    result = _export(proposal, quote_doc, calc, benefits, fmt="pdf")
    text = parse_pdf_text(result["bytes"])
    assert "proposal_no: PROP-2026-0117" in text


def test_ac4_pdf_footer_contains_export_time(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    result = _export(proposal, quote_doc, calc, benefits, fmt="pdf")
    text = parse_pdf_text(result["bytes"])
    assert NOW in text


def test_ac4_docx_footer_contains_proposal_no_and_time(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    result = _export(proposal, quote_doc, calc, benefits, fmt="docx")
    with zipfile.ZipFile(io.BytesIO(result["bytes"])) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    plain = re.sub(r"<[^>]+>", " ", xml)
    assert "proposal_no: PROP-2026-0117" in plain
    assert "exported_at: " + NOW in plain


def test_ac4_export_log_written(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    _export(proposal, quote_doc, calc, benefits, fmt="pdf")
    assert len(EXPORT_LOG) == 1
    assert EXPORT_LOG[0]["proposal_no"] == "PROP-2026-0117"
    assert EXPORT_LOG[0]["exported_at"] == NOW
    assert EXPORT_LOG[0]["format"] == "pdf"


def test_ac4_chapter7_amounts_match_quote_calc(fixtures):
    _, quote_doc, calc, _ = fixtures
    table = build_quote_table(calc)
    assert [(r["item"], r["amount_cents"]) for r in table] == [
        ("membership_year_1", 120000),
        ("onboarding_service", 30000),
        ("resource_matching", 45000),
    ]
    assert all(r["source"] == "sai_quote_calc" for r in table)


def test_ac4_quote_total_is_sum_of_lines(fixtures):
    _, _, calc, _ = fixtures
    assert quote_total_cents(calc) == 195000


# ---- Boundaries and route wiring ----

def test_unsupported_format_returns_400(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    with pytest.raises(ExportError) as excinfo:
        _export(proposal, quote_doc, calc, benefits, fmt="xlsx")
    assert excinfo.value.status == 400


def test_empty_claims_list_passes(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["ai_chapters"] = []
    assert pre_export_checks(proposal, quote_doc, benefits) == []


def test_blank_human_section_counts_as_missing(fixtures):
    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["human_sections"]["service_plan"] = "   "
    reasons = pre_export_checks(proposal, quote_doc, benefits)
    assert "human_section_missing" in reasons


def test_export_endpoint_returns_409_dict(fixtures):
    from app.modules.sai.routes import export_endpoint

    proposal, quote_doc, calc, benefits = fixtures
    proposal = copy.deepcopy(proposal)
    proposal["status"] = "draft"
    out = export_endpoint(proposal, quote_doc, benefits, calc, fmt="pdf", now=NOW)
    assert out["status"] == 409
    assert out["code"] == "REVIEW_REQUIRED"


def test_export_endpoint_returns_422_dict(fixtures):
    from app.modules.sai.routes import export_endpoint

    proposal, quote_doc, calc, benefits = fixtures
    quote_doc = copy.deepcopy(quote_doc)
    quote_doc["voided"] = True
    out = export_endpoint(proposal, quote_doc, benefits, calc, fmt="pdf", now=NOW)
    assert out["status"] == 422
    assert "quote_voided" in out["reasons"]
