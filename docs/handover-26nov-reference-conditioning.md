# Selected reference conditioning, 26 November 2026

Selected reference bindings now travel from the shot plan through KeyframeJob.reference_assets to the Gemini image
worker. The worker reads the recorded media-store object, verifies its SHA-256 and raster type, and sends the bytes
as image parts. Selected inputs take precedence over search references. Their IDs and hashes are recorded in output
reference credit lines, which the existing save path preserves in provenance.

Provider support is explicit: currently Gemini only. Other image routes hold before renting a pod rather than ignore
the selected reference or silently switch billing providers. Existing image jobs without selected inputs keep their
previous behavior. The shared contract is optional for compatibility with Dream Shorts and historical requests.

Reference inputs must be PNG, JPEG or WebP in s3 media storage with a recorded lowercase SHA-256; max four, at most
20 MB per image at execution. Missing hashes, unsupported formats and changed bytes stop before the image API call.
Cache keys include the selected asset IDs, locations, MIME types and content hashes. Legacy keys stay unchanged
when no selected references exist.

Verification:
- Focused conditioning, cache, shot-stage and lane tests: 37 passed.
- Full suite: 1,331 passed, 2 skipped, 2 dependency deprecation warnings, 13m 6s.
- Repository Ruff passed. Diff check passed.
- Full log: E:/project-data/outputs/source-gate-proof/conditioning-full-tests.log.
- No paid provider was called. Live visual conditioning quality is not tested.

Next: a source import flow that stores a raster image and calculates its hash automatically. The earlier SVG fixture
was only for the source editor proof and cannot be used for image conditioning. After importing an owned raster,
estimate one image test in INR and obtain a separate owner budget before running it.

Changes remain uncommitted on reconstruction/shot-proof.
