# clawhunt-2642-export-guard

ClawHunt #2642 (S5-SAI-042) sample repository: pre-export checks for
proposal export, plus the no-outbound-channel guard for the recruitment AI
module.

## What it does

- `POST /api/sai/proposals/{id}/export?format=docx|pdf` (see
  `app/modules/sai/routes.py`, wired to `src/export_guard.py`):
  - Precondition `status=approved` via `ensure_approved`; anything else
    returns **409 REVIEW_REQUIRED**.
  - Reference binding: the quote must be the quote the proposal cites
    (`proposal.quote_id == quote.quote_id`), the calc must belong to the
    same quote (`quote_calc.quote_id`), and every `benefit_id` the proposal
    cites must have a record that is `published`. A mismatched quote,
    a mismatched calc, or a missing benefit returns **422** with
    `quote_mismatch` / `benefit_missing`.
  - Chapter 7 pricing is filled from the approved `sai_quote_calc`
    (`build_quote_table`, amounts compared line by line against the quote
    document's own calc record). Every `amount_cents` must already be an
    integer — float, string and bool are refused, never coerced with
    `int()`; a differing amount returns **422** with `amount_mismatch`.
  - Pre-export checks run again at export time; any failure returns **422**
    with reason codes: `claims_unchecked`, `human_section_missing`,
    `quote_voided`, `benefit_unpublished`, plus `quote_mismatch`,
    `benefit_missing`, `amount_not_integer`, `amount_mismatch`,
    `quote_calc_missing` (no amount source: calc record missing, or the
    quote carries no usable calc), and `benefit_id_invalid` (an empty,
    blank, or non-string entry in `benefit_ids`, `benefit_ids` not a
    list, or `benefit_ids` missing or null — only an explicit empty list
    means no benefit is referenced). A missing amount source is refused,
    never passed through, and an empty quote_id binds to nothing, not
    even to another empty ID.
  - The exported file carries a real footer: the PDF footer is its own
    content-stream object at the bottom of the page; the DOCX footer is
    `word/footer1.xml`, referenced from the section properties. Both are
    verified with independent parsers (PyPDF for PDF, `zipfile` for DOCX);
    the export record is written to the export log.
- Outbound guard (`src/guard.py`): enumerates every route and dependency
  under `app/modules/sai` (AST-based) and asserts none references a platform
  mail, SMS, or message-push client — including shared modules the SAI code
  imports, traced transitively through the import graph (currently
  `app/shared/formatting.py`). Recruitment AI content may only leave the
  module as a file, only after review approval. There is no mail, SMS,
  WeChat, or mini-program message entry point in this module.
  Guard scope, stated exactly: only the SAI module plus its traced local
  imports are scanned; dynamic imports and third-party packages are not.
  `from package import submodule` resolves the alias as a submodule too,
  so a shared dependency reached only through that form is still traced.
  Resolving a submodule also traces every enclosing package's
  `__init__.py` (importing it executes that initialisation code), so an
  outbound client hiding in package initialisation is still caught.
  A file the guard cannot parse blocks the guard (fail-closed), never
  passes by being silently skipped.

## Run

```bash
bash setup.sh   # pytest + mutation check + guard + PDF check + MANIFEST
```

Expected output ends with `SELFTEST: PASS`.

Individual commands:

```bash
python3 -m pytest tests/ -q            # 67 tests
python3 scripts/mutation_check.py      # 8 mutations, all caught
python3 scripts/check_guard.py         # guard, run twice (3 routes, 7 files)
python3 scripts/check_export.py        # PDF/DOCX footer check (PyPDF + zipfile)
python3 scripts/make_manifest.py --check
```

## Evidence

`evidence/` holds the real run logs of this revision, each headed with the
tool versions used (Python 3.12.3, pytest 9.2.0, pypdf 6.21.4):

- `pytest-20261129.log` — full pytest run, 67 passed
- `mutation-20261129.log` — mutation self-proof, 8/8 caught
- `guard-20261129.log` — outbound guard, two runs
- `export-check-20261129.log` — PDF/DOCX footer verification

## Layout

- `src/export_guard.py` — approval gate, pre-export checks, PDF/DOCX export
- `src/guard.py` — outbound-channel guard (route enumeration + scan)
- `src/pdfutil.py` — minimal PDF text extraction used by tests
- `app/modules/sai/` — sample SAI module (export route + quote calc stub)
- `data/` — fictional proposal, quote, benefits (`fictional_samples.md`)
- `schema/export.schema.json` — shape of the export result
- `tests/` — 67 tests covering all 4 acceptance criteria, boundaries, and
  the 31st-batch rework (reference binding, amount comparison, real-footer
  verification with independent parsers, shared-dependency guard counterexample,
  missing-amount-source refusal, benefit_ids missing/null refusal,
  from-import submodule tracing, package __init__.py tracing,
  parse-failure blocking)
- `scripts/` — mutation self-proof, guard check, export check, MANIFEST tool
- `evidence/` — real run logs of this revision (pytest, mutation, guard, export check)

## Production wiring points

- Replace the in-memory proposal/quote/benefit fixtures with the real
  `sai_quote_calc`, quote, and benefit records; keep the same reason codes.
- Replace the minimal PDF/DOCX builders with the real exporters; keep the
  footer contract (`proposal_no` + export time) and the export log write.
- The guard's forbidden-token list must be extended to the platform's real
  client class names before production use; the scan itself stays the same.
- Sample boundaries: in-memory storage (`EXPORT_LOG` list), stub route and
  stub quote calculation; no real vendor endpoint and no real database are
  contacted anywhere in this sample.

## Data

All data is fictional. No real personal information, no real company names,
no customer names.
