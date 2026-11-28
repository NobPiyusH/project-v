# Reference image test, 26 November 2026

Owner approved a maximum of ₹15 for one reference-guided image. A separate video and shot were created with a ₹15
budget, using an original locally drawn lighthouse reference. The test ran in the local Temporal namespace
reference-proof, with background jobs disabled, so existing workflows stayed isolated.

Initially the configured pod image route held before the provider call. The isolated worker was restarted with
VIDEO_PROVIDER_KEYFRAMES=default, preserving the Premium Gemini choice. The one selected reference was sent to
gemini-nano-banana-2.1 once. Google responded HTTP 403 PERMISSION_DENIED, stating the billing account has an
outstanding balance. No image was produced. The shot is FAILED. The studio records ₹0 spend; this is not an
independent billing statement. Final pod dry-run: zero running pods.

Workflow: shot-redo-fced2875-1c73-4c65-bf89-ccc3bfe281a3-10f3abb0-073a-4bb5-9d25-80cc26d5766f.
Video: fced2875-1c73-4c65-bf89-ccc3bfe281a3. Reference:
E:/project-data/outputs/source-gate-proof/lighthouse-reference.png.

The selected-reference redo workflow now uses a Temporal replay patch with maximum one media activity attempt.
The Gemini worker bypasses model fallback and retry wrappers for that request. Mock test of a failing request
recorded exactly one call; focused workflow/reference tests: 59 passed, one skipped; Ruff passed. Full suite was
not run for this small follow-up. Save-failure activity retries ten times before showing FAILED; no repeated image
calls occur, but the dashboard says REDOING too long. Improve that failure-reporting behaviour next.

Owner action: resolve the billing account via Google AI Studio; never pay or alter billing on their behalf.
Afterward verify actual account charges and re-estimate before asking to use the remaining budget.
