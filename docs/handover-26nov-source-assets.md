# Source asset reconciliation, 26 November 2026

The generation request builders now reconcile shot source requirements before starting paid keyframe or clip work.
Both full batches and selected-shot redos pass through this gate. Estimates remain available.

The shot editor provides source status and records an existing asset ID from the same video plus clearance evidence.
Asset records must have a stored URI, provenance and a commercial-use licence. Required attribution must be present.
Archive and licensed footage must be non-generated and retain a source URL. Owner clearance and public-domain checks
require a recorded evidence note. A change in selected footage invalidates clearance recorded for another asset.

Final generated and diagram assets are outputs and are not demanded before they are created. External final footage
is checked before clip generation using the existing footage selection. Legacy plans without assetPlan remain readable.

Control and reconstruction inputs stay held because the current renderers cannot consume them. References can be
attached for owner review and traceability; this change does not send those attached assets to an image/video model.
The gate checks database records, not remote file availability or the legal validity of an owner's clearance statement.

When blocked, the existing stage failure/retry path displays the source problems. Record or repair the source
in the shot editor, then retry the stage. Existing Auto/Review/Manual modes remain in place.

Verification: final affected suite (source gate, video/shot stages, API, lane isolation): 60 passed.
Ruff and dashboard build passed. The full suite was started but its process session was lost before
the final summary could be recovered. Its cached clearance-test failure came from an assertion placement
already corrected; the final affected suite covers that correction. Do not claim a clean full-suite result
for this increment. No paid render was started; final reaper dry run reported zero pods and $0 spend today.

Next: add source ingestion with explicit reuse provenance, and connect approved references to renderer inputs
only where the selected provider actually supports them.

Dashboard proof completed on 26 November: actual built dashboard, real API and disposable Postgres.
REA 6.10.1 entered the asset ID and clearance note in the shot editor. The UI changed from
"Source needs attention" to "Source recorded". The generation request builder refused the missing
source, then passed the gate after binding; a test stop immediately after the gate prevented paid work.
One browser integration test passed. No production video or production database was modified.
Receipt: E:/project-data/outputs/source-gate-proof/receipt.json
Screenshot: E:/project-data/outputs/source-gate-proof/dashboard-after.png
The fixture was a handwritten geometric SVG. This proves attachment/clearance flow, not model use
of reference conditioning or footage quality. Remaining usability gap: raw asset IDs need an asset picker.
