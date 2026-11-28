# Fictional test data

All data in `data/` is fictional. No real personal information, no real
company names, no customer names.

- `proposals.json`: one approved fictional proposal `PROP-2026-0117`, with
  two AI chapters (3 verified claims) and 3 filled human sections.
- `quotes.json`: fictional approved quote `Q-2026-0042`, not voided, with a
  three-line `sai_quote_calc` (120000 + 30000 + 45000 = 195000 cents).
- `benefits.json`: two fictional member benefits, both `published`.

Negative cases (draft proposal, voided quote, unchecked claim, missing
human section, unpublished benefit) are built inside the tests, not stored
as data files.
