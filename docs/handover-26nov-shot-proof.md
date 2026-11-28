# Project V shot planning and proof checkpoint, 26 November 2026

Work is in the local `reconstruction/shot-proof` branch. The branch preserves the existing visible-event work and the Dream Shorts lane stays independent.

- AI-generated shot plans require a subject, action, start state and a different end state. Stock fallbacks share this check. Diagram shots use their own animation specifications.
- Imported beats accept `visibleEvent` and `soundMoment`. Missing events in older plans are warnings. A supplied event with missing or identical states fails validation. Imported scene boundaries are preserved.
- Generated plans reject camera move changes within a scene. The Fun Camera job builder reuses one tested preset per newly generated scene. Imported plans retain their explicit per-beat presets and show the existing camera warnings. The real camera motion still needs a live check.
- The keyframe Inspector treats near-duplicates as failures and uses the existing review and paid-redo policy.
- A multi-shot draft run asks before it renders one eligible proof shot. The draft appears in Shots. Accepting it opens a separate batch estimate and approval. The accepted draft is excluded from the batch. Proof length follows the existing shot and provider settings. The remaining subset uses separate keyframes under the existing camera chain rule.
- If saving the proof fails, Retry uses the media result already held by Temporal.

The mocked workflow tests cover accepting and rejecting the proof, approving the batch separately, and retrying a failed save without rendering twice. No new paid calls or pods were started in this reconstruction. The RunPod dry-run reaper listed zero pods.

Live validation is pending on the studio's Wan route. The earlier Pruna clip is reference only. Keep the next test to one shot and confirm its spend before starting. The new preview tier, advisory clip judge, and provider or sampler comparisons are separate work.

Verification: Ruff passed. The full sweep recorded 1,294 passed, 2 skipped, and one test that counted all imported-plan warnings as narration warnings. Its corrected assertion passed on rerun. Targeted final checks also passed for the real database camera preset assignment, imported events, the Inspector, Temporal proof approvals and recovery, and lane isolation.
