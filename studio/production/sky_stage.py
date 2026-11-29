r"""Sky / object layer (SKY_LAYER, a step at the end of DRAFT_GEN and FINAL_GEN; owner approved 29 Nov 2026 "one general step" instead of a
Moon-only one): a plan beat that names a `skyPlate` (a local PNG under E:\project-data or the repo) gets that plate laid over its clip's sky,
following the clip's own push-in (tools/blender/earth_rings/sky_replace.py, run by the media worker's `sky_layer_composite`).

- The control plane builds the request and saves the result (database work); the composite is media work. Free (laptop CPU): no cost entry.
- The original clip is kept as an asset; the composite is a NEW asset of the same clip kind (draft/final) with derived_from = the original and
  its own Provenance row, and becomes the shot's active clip. The original stays a take the owner can pick back. A re-run always starts from
  the original, never from an earlier composite.
- Shots without a plate are left alone (Rs 0); a plan without any plate skips the step.
- MOON_LAYER is untouched: it composites a moving Moon over the whole finished master after ASSEMBLY (scale curve, glow, caption), which is a
  different job from replacing one shot's sky.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from studio.assets.asset_store import NewAsset
from studio.config import REPO_ROOT
from studio.production.support import StageSupport
from studio.workflow.types import StageResult

MODEL = "sky layer (tools/blender/earth_rings/sky_replace.py)"
PLATE_ROOTS = (Path(r"E:\project-data"), REPO_ROOT)


def plate_problem(path: str | None) -> str | None:
    r"""None when `path` is a usable plate (an existing PNG under E:\project-data or the repo), else why not."""
    if path is None or not str(path).strip():
        return "skyPlate is empty"
    p = Path(str(path).strip())
    if p.suffix.lower() != ".png":
        return f"skyPlate must be a .png picture (got {path!r})"
    try:
        resolved = p.resolve()
    except OSError:
        return f"skyPlate {path!r} is not a valid path"
    if not any(resolved.is_relative_to(r.resolve()) for r in PLATE_ROOTS):
        return rf"skyPlate must be under E:\project-data or the repo (got {path!r})"
    if not resolved.is_file():
        return f"skyPlate {path!r} does not exist"
    return None


class SkyLayerStage(StageSupport):
    def request(self, video_id: uuid.UUID, kind: str, only: list[uuid.UUID] | None = None) -> dict[str, Any]:
        """The media request for this clip kind (draft | final), or {"skip": reason}. only: the shots of a partial batch (None = all)."""
        column = "final_clip_asset_id" if kind == "final" else "draft_clip_asset_id"
        rows = self.db.rows(
            f"""
            SELECT s.id, s.prompt_json::text AS prompt_json, s.{column} AS clip, a.uri_hot, a.derived_from, p.model,
                   row_number() OVER (ORDER BY sc.ord, s.ord) AS number
            FROM shot s JOIN scene sc ON sc.id = s.scene_id
            LEFT JOIN asset a ON a.id = s.{column} LEFT JOIN provenance p ON p.id = a.provenance_id
            WHERE sc.video_id = %(v)s ORDER BY sc.ord, s.ord
            """,
            {"v": video_id},
        )
        jobs = []
        for r in rows:
            plate = json.loads(r["prompt_json"] or "{}").get("skyPlate")
            if not plate or r["clip"] is None or (only is not None and r["id"] not in only):
                continue
            clip, uri = r["clip"], r["uri_hot"]
            if r["derived_from"] is not None and (r["model"] or "") == MODEL:  # re-run: lay the plate over the original, not the last composite
                clip, uri = r["derived_from"], self.d.assets.uri_of(r["derived_from"])
            jobs.append({"shotId": str(r["id"]), "shotNumber": int(r["number"]), "clipAssetId": str(clip), "clipUri": uri, "platePath": plate,
                         "kind": kind})
        if not jobs:
            return {"skip": "No sky plates in this plan."}
        return {"videoId": str(video_id), "kind": kind, "jobs": jobs}

    def save(self, video_id: uuid.UUID, req: dict[str, Any], r: dict[str, Any]) -> StageResult:
        column = "final_clip_asset_id" if req["kind"] == "final" else "draft_clip_asset_id"
        by_shot = {j["shotId"]: j for j in req["jobs"]}
        made = []
        with self.db.transaction():
            for res in r.get("results") or []:
                job = by_shot[res["shotId"]]
                original = uuid.UUID(res["clipAssetId"])
                src = self.db.rows("SELECT a.clip_kind, a.fps, p.licence_id, p.ai_generated FROM asset a JOIN provenance p ON p.id = a.provenance_id "
                                   "WHERE a.id = %(a)s", {"a": original})[0]
                prompt = json.dumps({"platePath": job["platePath"], "plateSha256": res.get("plateSha256"), "from": str(original)},
                                    separators=(",", ":"))
                asset = self.d.assets.create(NewAsset(video_id, "video", res["videoUri"], "video/mp4", res["width"], res["height"],
                                                      res["durationSec"], "projectv", MODEL, prompt, None, src["licence_id"], bool(src["ai_generated"])))
                shot = uuid.UUID(res["shotId"])
                self.db.execute("UPDATE asset SET shot_id = %(s)s, clip_kind = %(k)s, fps = %(f)s, derived_from = %(o)s WHERE id = %(a)s",
                                {"s": shot, "k": src["clip_kind"], "f": src["fps"], "o": original, "a": asset})
                self.db.execute(f"UPDATE shot SET {column} = %(a)s, updated_at = now() WHERE id = %(s)s", {"a": asset, "s": shot})
                made.append(f"#{job['shotNumber']}")
        summary = (f"Sky layer: plate laid over the sky of shot{'' if len(made) == 1 else 's'} {', '.join(made)} (free, on the laptop). "
                   "The original clips are kept as takes.")
        return StageResult.of(summary, json.dumps({"skyShots": made}, separators=(",", ":")))
