# clawhunt-2642-export-guard

ClawHunt #2642 (S5-SAI-042) sample repository: pre-export checks for
proposal export, plus the no-outbound-channel guard for the recruitment AI
module.

## What it does

- `POST /api/sai/proposals/{id}/export?format=docx|pdf` (see
  `app/modules/sai/routes.py`, wired to `src/export_guard.py`):
  - Precondition `status=approved` via `ensure_approved`; anything else
    returns **409 REVIEW_REQUIRED**.
  - Chapter 7 pricing is filled from the approved `sai_quote_calc`
    (`build_quote_table`, amounts compared against the quote calc).
  - Pre-export checks run again at export time; any failure returns **422**
    with reason codes: `claims_unchecked`, `human_section_missing`,
    `quote_voided`, `benefit_unpublished`.
  - The exported file footer carries `proposal_no` and the export time;
    the export record is written to the export log.
- Outbound guard (`src/guard.py`): enumerates every route and dependency
  under `app/modules/sai` and asserts none references a platform mail,
  SMS, or message-push client. Recruitment AI content may only leave the
  module as a file, only after review approval. There is no mail, SMS,
  WeChat, or mini-program message entry point in this module.

## Run

```bash
bash setup.sh   # pytest + mutation check + guard + PDF check + MANIFEST
```

Expected output ends with `SELFTEST: PASS`.

Individual commands:

```bash
python3 -m pytest tests/ -q            # 30 tests
python3 scripts/mutation_check.py      # 8 mutations, all caught
python3 scripts/check_guard.py         # guard, run twice
python3 scripts/check_export.py        # PDF footer check
python3 scripts/make_manifest.py --check
```

## Layout

- `src/export_guard.py` — approval gate, pre-export checks, PDF/DOCX export
- `src/guard.py` — outbound-channel guard (route enumeration + scan)
- `src/pdfutil.py` — minimal PDF text extraction used by tests
- `app/modules/sai/` — sample SAI module (export route + quote calc stub)
- `data/` — fictional proposal, quote, benefits (`fictional_samples.md`)
- `schema/export.schema.json` — shape of the export result
- `tests/` — 30 tests covering all 4 acceptance criteria and boundaries
- `scripts/` — mutation self-proof, guard check, export check, MANIFEST tool

## Production wiring points

- Replace the in-memory proposal/quote/benefit fixtures with the real
  `sai_quote_calc`, quote, and benefit records; keep the same reason codes.
- Replace the minimal PDF/DOCX builders with the real exporters; keep the
  footer contract (`proposal_no` + export time) and the export log write.
- The guard's forbidden-token list must be extended to the platform's real
  client class names before production use; the scan itself stays the same.

## Data

All data is fictional. No real personal information, no real company names,
no customer names.
