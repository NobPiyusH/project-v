# Asset picker handover, 26 November 2026

The shot source editor now selects from assets belonging to the current video. Each candidate shows its filename,
kind and short ID; the chosen image shows a preview, provider, generated status, licence and commercial-use flag.
Changing selection clears the draft clearance note. Existing final footage remains selected through footage controls.

The candidate endpoint is GET /api/shots/{shot_id}/source-candidates. It resolves the shot's video server-side
and only returns assets in that video. The existing binding endpoint still rejects assets from other videos.
This is a catalogue and provenance feature; selected references are not yet conditioned into generation.

Verification:
- Real built dashboard + API + disposable Postgres browser proof passed using REA 6.10.1.
- The proof selected the owned SVG from the dropdown, recorded clearance and observed the gate clear.
- Another video's asset was excluded. Provider calls stopped immediately after the source gate.
- Targeted browser/source/API/lane run: 23 passed.
- Full repository suite: 1,326 passed, 2 skipped, 2 dependency deprecation warnings in 14m 4s.
- Repository Ruff and dashboard production build passed. No paid generation was started.

Evidence:
- E:/project-data/outputs/source-gate-proof/picker-after.png
- E:/project-data/outputs/source-gate-proof/receipt.json
- E:/project-data/outputs/source-gate-proof/picker-full-tests.log
- Browser test harness: E:/test_source_dashboard_proof.py

Changes remain uncommitted on reconstruction/shot-proof. Next: connect a selected reference to a provider
that accepts reference conditioning, with explicit support checks and cache keys accounting for source identity.
