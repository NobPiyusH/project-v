# Reconstruction audit and handover — 26 November 2026

Scope: the video pipeline, its relationship to the separate Dream Shorts lane, existing reference uploads,
provenance, generation gates, retry policy, budget previews and GPU watchdog. Existing uncommitted work and media
were preserved. No external paid calls, image generations or GPU rentals were started during this audit.

## Findings addressed

1. Main KEYFRAMES batches could retry paid selected-reference requests even though selected-reference shot redos
   were single-attempt. A Temporal replay patch now makes such media activities single-attempt and disables model
   fallback/retry for that request. Jobs without selected references retain their prior behaviour.
2. All-failed keyframe saves raised a deterministic RuntimeError which Temporal retried repeatedly. The control
   activity now marks that specific result as non-retryable, while unrelated storage failures retain their retry path.
3. Imported plans with an asset plan but no new-style intent silently lost the asset plan on shot persistence.
   Asset requirements now persist independently and missing references block generation.
4. Imported and generated plans could specify a final asset kind incompatible with the selected execution lane.
   AI-video finals must now be generated; stock and diagram finals remain restricted to their real lanes.
5. Selected NASA/Commons footage did not populate structured source URL and attribution fields, so the source
   gate could reject otherwise valid footage. New selections now save structured provenance; Commons without
   attributable credit remains held rather than inventing credit. Existing assets were not rewritten.
6. A stock miss silently fell back to AI while an explicit plan still required archive/stock footage. Such plans
   now hold before paid generation; legacy stock shots without explicit asset plans retain the previous fallback.
   Status text describes the hold instead of promising an automatic AI fallback.
7. Attribution checks now include per-asset credit requirements and reject blank credit text, even if the general
   licence says attribution is optional.
8. GPU preview and clip estimate messages no longer claim a live quote when pricing may use a configured fallback.

## Verification

- Final affected-code suite: 161 passed (references, source gate, upload, shot planning, imported plans, stock,
  footage, clip stage, GPU pricing, Temporal refusal and independent lane tests).
- Additional quote and broker suite: 97 passed. Repository Ruff passed.
- Full suite started before the final stock/import/credit/label corrections; its result applies to the earlier
  collected code snapshot only: 1,364 passed, 2 skipped, 2 dependency deprecation warnings.
  Log: E:/project-data/logs/audit-reconstruction-verified.log. The 161-test final affected-code run and
  the 97-test quote/broker run cover the subsequent changes; do not label the full run as final-code coverage.
- No paid service was called. Final pod reaper check reported zero running pods and $0 GPU spend.

## Remaining CTO priorities

- Google AI Studio rejected the prior reference image test with a billing-account outstanding-balance 403.
  A live visual reference-conditioning result remains unproven.
- Source clearance remains an owner statement, not automatic legal verification; uploaded source bytes are hashed.
- A single-shot proof does not exercise the separate multi-shot proof checkpoint; validate that workflow with a
  free mocked integration first and an explicitly budgeted live proof after billing and GPU approval.
- Production still contains placeholder stages, including parts of final audio and packaging. Their labels should
  not be mistaken for completed capabilities. Vast has adapter code but is not enabled in the current broker wiring.
- The current fallback quote wording is honest but does not expose the exact chosen hourly rate as a snapshot.
  Add quote identity and expiry to estimate/approval and recheck against the cap before renting.
- Review per-video budget reservation under concurrent jobs before enabling unattended parallel paid generation.

Changes remain uncommitted on reconstruction/shot-proof. Never modify user media or old live workflows as cleanup.
