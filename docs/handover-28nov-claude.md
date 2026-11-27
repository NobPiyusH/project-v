# Claude handover | 28 November 2026

Resume on reconstruction/shot-proof in C:/dev/project-v. Base before this note was e6db830. The working checkout contains substantial uncommitted dashboard, studio, worker, test and media work. This commit carries only the handover. A fresh clone of this commit lacks those working changes and the local evidence files below.

## Start with the user's reported failure

The user edited a story and saw the old story after refresh or redo. The 27 November script-edit note records a fix that saves both the current script and imported plan together. It also records that three earlier edits were left in history and that the separately managed workflow worker had not been restarted. Verify current behavior before making another fix. The review/logging note records six failed Earth-rings keyframes on hold and pending worker activation at the time. Inspect the current dashboard state before assuming either hold is still active.

First read docs/handover-27nov-script-edit.md, docs/handover-27nov-review-fixes-logs.md and docs/earth-rings-short-proof.md in the existing checkout. Follow AGENTS.md for startup, spend and worker coordination. The reaper log read during handover ended on 25 November; live pod state on 28 November is unverified.

## Recommended first task | free regression

1. Use a separate test video or fixture with two shots and fake providers. Change one narration line and its spoken state, save, refresh and reopen. Confirm the saved text and spoken state in the UI and imported plan.
2. Redo only the edited shot. Capture the actual worker input and assert it contains the saved revision and approved reference. Check the other shot and its approval survive. Repeat after a double click and a simulated dropped response. Count logical attempts and fake charges.
3. Trace dashboard/src/pages/ScriptEditor.tsx through studio/api/video_routes.py, studio/video/service.py (redo_shots), studio/workflow/activities.py and studio/workflow/video_production.py. Start with studio/tests/test_video_api.py and studio/tests/test_video_workflow.py. Reuse existing guards where the trace shows they already work.
4. If a gap is reproduced, separate stale-revision protection from attempt idempotency. A deliberate new take needs a new attempt ID. A retry of the same submission must reconnect. Bind the estimate and budget check to the same revision, provider, inputs and attempt count the worker will execute. Report the failing and passing evidence before a paid shot.

## Research Claude can reuse

- InVideo's published CLI contract describes state_token on edits, revision_conflict, dry-run estimates, credit caps, idempotency keys and sequence URLs for reconnecting. Only the Apache-licensed launcher was traced with REA and an offline fixture. Its hosted implementation is unknown. Pinned source https://github.com/invideoio/cli/tree/ebe91b54c7945b3cfe4819846c1c3b1aa046af8d ; local evidence E:/invideo-rea-launcher.json and E:/invideo-launcher-trace.json.
- Revid's MIT example client separates estimateCredits, render and waitFor(pid). Supplied-only media is an explicit request option. An offline fixture exercised ready and failed responses. Internal routing and billing guarantees are unknown. Pinned source https://github.com/tmakersas/revid-skills/tree/50654fac48ee214932727d7ea554a65169e6f278 ; local evidence E:/revid-rea-client.json and E:/revid-offline-trace.json.
- Gennie's documented production suggests tying a factual detail to its source and evaluating two adjacent shots with narration. For a separate Earth-rings proof, use one approved geometry and label both shots hypothetical. See E:/project-data/reports/gennie-production-study.md and E:/gennie-rea-evidence.json. See E:/project-data/reports/utopai-rea-project-v-report-27nov.md for reference conditioning and cost observations.

## Verification and spend

This handover is documentation only. No application tests, service restarts, live generation or paid calls were performed for it. Spend Rs 0. Historical results from 27 November apply to the snapshots identified in their notes: 1,372 passed and 2 skipped before logging changes; 39 focused tests and Ruff passed after logging. Verify the current tree and loaded worker versions before claiming those results for a new run.
