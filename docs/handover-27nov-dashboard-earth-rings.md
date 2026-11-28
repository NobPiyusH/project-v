# Dashboard image estimate and Earth-rings plan — 27 November 2026

The video storyboard and individual shot editor request an estimate and user confirmation before starting an image redo. The API validates ownership and duplicate selections; estimates use configured pricing or the current pod picture time estimate. Routing and actual charges may differ, and this is not a provider price quote or a guaranteed spending cap. Existing server-side budget rules remain unchanged. This UI confirmation does not add an API-level approval boundary.

Image selector no longer claims a fixed Gemini price or free Modal; Create labels distinguish Dream Shorts from science Shorts in the video lane. The six-shot 30-second plan is docs/shorts/earth-rings-plan.json, validated with the imported-plan parser. No video or image was generated, no paid provider called, and no GPU rented.

Validation: dashboard build, Ruff, and the two targeted image-estimate API tests passed. Full test suite was started; consult the session output for its final result. Pod reaper dry run reported zero pods.

Full final suite: 1,367 passed, 2 skipped, 2 dependency warnings in 12m54s. Earth-rings project b280c3a1-9610-404c-826b-d6f8a708ddd6 was created through the local studio API with MANUAL stages, approve-paid-first and ₹5.26 cap; production workers were not started, so the project remains CREATED and no paid call occurred. Dashboard and backend were started for viewing, with periodic jobs disabled. Windows computer-use helper could not start because its sandbox rejected the E: root path; project creation used the same API the dashboard calls.
