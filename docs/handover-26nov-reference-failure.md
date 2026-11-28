# Reference redo failure handling, 26 November 2026

Selected-reference shot redos now detect an all-failed Gemini media result in the workflow and mark each shot FAILED
immediately with its provider error. They do not call the save activity that previously retried a deterministic
failure ten times. A Temporal patch marker preserves replay behaviour for existing workflows. Partial or successful
results still use the existing save path; pod and reused results are excluded from this fast-failure path.

Verification: a time-skipping Temporal test simulated a 403 provider refusal, observed exactly one image activity,
no save activity and a FAILED shot. Additional tests cover successful and empty outputs, and assert the single-attempt
policy. Full suite: 1,344 passed, 2 skipped, 2 dependency deprecation warnings in 13m 14s. Repository Ruff passed.
Log: E:/project-data/outputs/source-gate-proof/failure-fix-full-tests.log.

No paid request was made during this fix. Google AI Studio reported an outstanding billing balance during the earlier
separate image test; owner must resolve billing before a live image can be generated. Changes remain uncommitted.
