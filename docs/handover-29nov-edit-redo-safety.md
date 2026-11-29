# Edit and redo safety | 29 November 2026

Owner approval: "do do" (29 Nov 2026). Branch `reconstruction/shot-proof`. Free work only: Rs 0 spent, no pod, no account touched.

## What it does (plain words)

1. **Version stamp.** The script and shot plan of a video have a version number (`video.content_revision`). The dashboard reads it with the
   production view and sends it back with every line edit, shot prompt edit, source change and redo. If someone (another tab, a stage
   rewrite) changed the video in between, the studio answers 409 `revision_conflict` with the current text instead of saving or spending.
   Old callers that send no version still work; the log says `revision_missing`. New script versions, new shot plans and applied
   Creative Director prompts also move the version.
2. **One ID per paid attempt.** Shot, clip and voice redos write a `paid_attempt` row (attempt ID + idempotency key) before the workflow
   starts. A double click, a lost reply or a refresh while it runs gets the same attempt back (no second workflow, no second bill). A new
   take after the last one finished gets a new attempt (take + 1) on the same shots. `GET /api/videos/{id}/attempts` lists them.
3. **Quote matches the job.** The shot and clip estimates return `quoteHash` over revision, provider, model, reference assets, frames,
   number of generations and attempts allowed. The request activity recomputes it before anything is rented or called; a different hash
   stops the run (`QuoteChanged`, not retried) and the owner sees a new estimate next time. Code: `studio/ledger/quote.py`,
   `studio/video/redo_stamp.py`.
4. **Provider actually used.** The attempt keeps `provider_requested`, `provider_used` and the provider job id when the worker reports one.
   Routing rows of the redo get `routing_decision.provider_used`; its cost rows get `attempt_id` and `provider_requested` (their
   `provider_id` was already the provider billed).
5. **Rejected takes and cost per accepted second.** A redo records the replaced take in `rejected_take` with the owner's notes as the
   reason; `POST /api/videos/{id}/takes/reject` records one without a redo. `GET /api/videos/{id}/cost` now returns `acceptedSeconds`,
   `costPerAcceptedSecondInr` and `rejectedTakes`; the video page shows the number.

Workflow change: `ShotRedoWorkflow`, `ClipRedoWorkflow` and `VoiceRedoWorkflow` take the stamped path only under
`workflow.patched("2026-11-29-edit-redo-safety")` and only when the input has a stamp, so old histories replay unchanged.

## Not done

- Voice redos have no quote (there is no voice estimate route); they get the version check and the attempt row only.
- `SourceAssets.tsx` and `ReferenceUpload.tsx` do not send the version yet (allowed as old callers, logged).
- The main pipeline's own paid stages (not owner redos) get no attempt rows; their cost rows already name the provider billed.
- No worker reports a provider job id today; the column fills when one does.

## Verification (29 Nov 2026)

- Full suite 1,381 passed, 2 skipped (Docker up); ruff clean; dashboard build clean. New tests: `studio/tests/test_edit_redo_safety.py`.
- Control plane and `studio.worker` restarted; migration V49 applied on the live database.
- Free live check on a throwaway Earth-rings video (all stages Manual, budget Rs 1, archived after): line edit at revision 2 saved
  (now 3, imported plan updated too); a second edit based on revision 2 got 409 `revision_conflict` with the current text; a stale
  re-voice request also got 409 and created no attempt.
- Spend: Rs 0.05 (est). Not from this feature: the approval notes typed during the check triggered the Producer's "learn rules" text
  call. It added a junk PLAN rule ("Allow free live checks for edit/redo safety."), which was disabled (not deleted), id `364a8200`.
  Lesson: approve test videos without notes.
