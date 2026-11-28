# Gemini single-attempt routing — 26 Nov 2026

Single-attempt keyframe generation now selects an eligible project through the Gemini pool, records its health, and makes at most one provider call. Temporary errors do not cause a failover within that attempt. Billing, daily quota, invalid-key, permission and timeout failover safeguards remain unchanged. Pool configuration still determines which projects and keys are available; no secrets were inspected.

Focused Gemini pool and reference-conditioning tests: 19 passed. Ruff: passed. The full pytest suite was started; see session report for its result. No live Gemini call or GPU rental was made for this change. The last available reaper log showed zero pods, but is historical rather than a live provider check.
