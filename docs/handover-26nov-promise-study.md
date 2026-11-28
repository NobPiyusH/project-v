# Promise public study handover, 26 November 2026

Branch: `reconstruction/shot-proof`. These changes remain uncommitted.

REA 6.10.1 captured five public Promise pages. Evidence is at `E:\promise-rea-evidence.json`.
The study and source links are in `docs/promise-public-study.md`. The capture did not access MUSE.

## Changed

- `AssetPlan` names a shot's final asset, references, control and reconstruction inputs, required rights check,
  and optional continuity anchor.
- Director output with an intent must contain exactly one final planned asset. The final kind must match a stock
  or diagram lane. Unavailable lanes fail with their lane error before asset validation.
- Imported plans can carry the asset plan. Shot storage retains it in `prompt_json`; the dashboard shows it.
- Legacy imported plans remain readable. No new reconstruction execution lane or paid call was added.

## Verification

- Focused shot, import and lane tests: 48 passed, 26 skipped when Docker was down.
- Docker restarted; Postgres, Temporal and SeaweedFS running.
- Full `uv run --group dev --group studio python -m pytest -q`: 1,313 passed, 2 skipped,
  2 third party deprecation warnings, 15m 9s.
- `uv run --group lint ruff check .`: passed.
- `npm --prefix dashboard run build`: passed.
- Pod reaper dry run before the full suite: 0 pods, $0 estimated GPU spend today. No paid render or API call
  was made in this Promise study.

## Next

Reconcile planned assets against actual asset and provenance records before paid generation. Verify source rights
and owner clearance, then test a single owner supplied control asset. The plan metadata alone does not prove
those requirements are satisfied. Review the REA study before choosing a reconstruction lane implementation.
