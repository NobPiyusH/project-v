# Promise public production study

Date: 26 November 2026

## Evidence boundary

REA 6.10.1 captured Promise's public home, MUSE, Generation Company, Final Twist and Disney Demo Day pages.
The canonical bundle is `E:\promise-rea-evidence.json`, evidence id
`ev_9deaa996a2f56cec447947c377ff50e4ec195b8ac51e7b25a7fe723ced038fc4`.

The capture includes public DOM, accessibility, URL, screenshot and bounded network observations. The Wix
pages exceeded the network event budget, so network coverage is incomplete. We did not inspect MUSE's private
product or infer its implementation from the marketing site.

## Public findings

- [MUSE](https://www.promise.ai/muse) describes production orchestration from script analysis and budgeting
  through asset creation and delivery, with visual consistency, provenance and rights management.
- [The Generation Company](https://www.promise.ai/the-generation-company) describes artists working with
  researchers and filmmakers, including hybrid VFX and custom workflows when existing tools fall short.
- [Final Twist](https://www.promise.ai/post/inside-harlan-coben-s-final-twist-using-hybrid-production-to-reconstruct-crime-scenes)
  describes archival photographs and footage, AI enhancement, a Gaussian splat, artist geometry and texture
  repair, then a live performance against the reconstructed environment.
- [Disney Demo Day](https://www.promise.ai/post/promise-showcases-artist-led-ai-filmmaking-at-disney-demo-day)
  describes one gray box actor performance as the control for several cinematic worlds.

## Cinestack decision

A shot plan now names the final asset, its references, control material and reconstruction inputs. Each planned
asset has a concrete requirement and a rights or provenance check. A continuity anchor records what must remain
stable across shots. New director output with an intent must contain exactly one final planned asset. A stock or
diagram final must match its lane. Legacy imported plans remain readable, and imported asset plans are retained.
The dashboard shows this plan before rendering.

This is planning metadata. The rights checks are requested, not verified by this change. The planned assets
are not yet reconciled against acquired files, and reconstruction is not a runnable production lane.

## Next production increment

Reconcile each planned asset with actual asset and provenance rows, and block the next paid stage when required
sources or clearances are missing. Then add a small owner supplied control asset test before a reconstruction lane.
