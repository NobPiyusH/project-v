"""A quote that matches the exact job (InVideo/Revid style: the estimate and the run are the same request).

The estimate shown before a paid redo hashes every cost-bearing field (revision, provider, model, reference assets, duration, number of
generations and the attempts allowed). The worker request is hashed the same way just before it is sent; when the hashes differ, something
that changes the price moved after the owner saw it, and the run is refused instead of spending a different amount.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


class QuoteChangedError(RuntimeError):
    """The job about to run is not the job that was quoted. Refused before any money is spent."""


def quote_hash(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:16]


def keyframe_fields(revision: int, jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """jobs: one per picture, {shot, provider, model, refs}. A shot with selected references runs once (no retry: each try is billed)."""
    rows = sorted(({"shot": str(j["shot"]), "provider": j.get("provider"), "model": j.get("model"),
                    "refs": sorted(str(r) for r in j.get("refs") or [])} for j in jobs), key=lambda r: r["shot"])
    return {"kind": "shot", "revision": int(revision), "jobs": rows, "count": len(rows),
            "maxAttempts": 1 if any(r["refs"] for r in rows) else 3}


def keyframe_fields_from_request(revision: int, request: dict[str, Any]) -> dict[str, Any]:
    """The same fields, read from the request the media worker receives."""
    jobs = []
    for j in request.get("jobs") or []:
        jobs.append({"shot": j.get("shotId"), "provider": j.get("provider"), "model": j.get("podModel"),
                     "refs": [r.get("assetId") for r in j.get("referenceAssets") or []]})
    return keyframe_fields(revision, jobs)


def clip_fields(revision: int, kind: str, provider: str, model: str | None, jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """jobs: one per paid clip, {shot, take, mode, image, frames, camera}. Clips are never retried (a retry pays again)."""
    rows = sorted(({"shot": str(j["shot"]), "take": int(j["take"]), "mode": j.get("mode"), "image": j.get("image"),
                    "frames": int(j.get("frames") or 0), "camera": j.get("camera")} for j in jobs if j.get("mode") != "diagram"),
                  key=lambda r: (r["shot"], r["take"]))
    return {"kind": f"clip_{kind}", "revision": int(revision), "provider": provider, "model": model, "jobs": rows, "count": len(rows),
            "maxAttempts": 1}


def clip_fields_from_request(revision: int, kind: str, request: dict[str, Any]) -> dict[str, Any]:
    jobs = [{"shot": j.get("shotId"), "take": j.get("take"), "mode": j.get("mode"), "image": j.get("imageUri"), "frames": j.get("numFrames"),
             "camera": j.get("camera")} for j in request.get("jobs") or []]
    provider = str(request.get("provider"))
    return clip_fields(revision, kind, provider, request.get("omniModel") if provider == "omni" else None, jobs)
