"""Reconcile shot source requirements with recorded assets before generation."""
from __future__ import annotations

import json
import uuid


def report(db, shot, clips=False):
    prompt = json.loads(shot["prompt_json"] or "{}")
    bindings = prompt.get("assetBindings", {})
    out = []
    for index, item in enumerate((prompt.get("assetPlan") or {}).get("assets", [])):
        # Finals are outputs until footage selection; they cannot be required before creation.
        if item["role"] == "final":
            if item["kind"] in ("owner_asset", "reconstruction"):
                out.append({"index": index, "requirement": item["requirement"], "role": item["role"],
                            "binding": {}, "ready": False,
                            "problems": ["this final asset type has no supported production lane"]})
                continue
            if not clips and prompt.get("stockFallback") and not shot.get("footage_asset_id"):
                out.append({"index": index, "requirement": item["requirement"], "role": item["role"],
                            "binding": {}, "ready": False,
                            "problems": ["no planned stock footage was found; select footage or revise the plan before generation"]})
                continue
            if not clips or item["kind"] in ("generated", "diagram"):
                continue
            selected = str(shot.get("footage_asset_id") or "")
            binding = bindings.get(str(index), {})
            if binding.get("assetId") != selected:
                binding = {}
            binding = {**binding, "assetId": selected}
        else:
            binding = bindings.get(str(index), {})
        problems = []
        asset_id = binding.get("assetId")
        rows = []
        try:
            aid = uuid.UUID(asset_id) if asset_id else None
        except (ValueError, TypeError, AttributeError):
            aid = None
        if aid:
            rows = db.rows(
                "SELECT a.id, a.video_id, a.uri_hot, p.id AS provenance_id, p.ai_generated, "
                "p.source_url, p.attribution_text, p.credit_required, l.commercial_use, l.attribution_required "
                "FROM asset a LEFT JOIN provenance p ON p.id = a.provenance_id "
                "LEFT JOIN licence l ON l.id = p.licence_id WHERE a.id = %(a)s", {"a": aid})
        if not rows:
            problems.append("attach an existing asset")
        else:
            asset = rows[0]
            if str(asset["video_id"]) != str(shot["video_id"]):
                problems.append("asset belongs to another video; import it into this video first")
            if not asset["uri_hot"] or not asset["provenance_id"]:
                problems.append("asset needs a stored location and provenance")
            if asset["commercial_use"] is not True:
                problems.append("commercial licence is missing or disallowed")
            if (asset["attribution_required"] or asset["credit_required"]) and not (asset["attribution_text"] or "").strip():
                problems.append("required attribution is missing")
            if item["kind"] in ("archive", "licensed_footage") and (asset["ai_generated"] or not asset["source_url"]):
                problems.append("archive or footage needs a real source URL and non-generated provenance")
            if item["rightsCheck"] in ("verify_owner_clearance", "verify_public_domain") and not binding.get("clearanceNote", "").strip():
                problems.append("record the clearance evidence")
        if item["role"] in ("control", "reconstruction_input"):
            problems.append("this input role has no supported renderer yet")
        out.append({"index": index, "requirement": item["requirement"], "role": item["role"],
                    "binding": binding, "ready": not problems, "problems": problems})
    return out


def shots(db, video_id, only=None):
    rows = db.rows("SELECT s.id, s.ord, sc.video_id, s.prompt_json::text AS prompt_json, s.footage_asset_id "
                   "FROM shot s JOIN scene sc ON sc.id = s.scene_id WHERE sc.video_id = %(v)s ORDER BY s.ord",
                   {"v": video_id})
    return [s for s in rows if only is None or s["id"] in only]


def require_sources(db, video_id, only=None, clips=False):
    problems = [f"Shot {s['ord'] + 1}: {item['requirement']}: {'; '.join(item['problems'])}"
                for s in shots(db, video_id, only) for item in report(db, s, clips) if not item["ready"]]
    if problems:
        raise RuntimeError("Source assets need attention before generation. " + " | ".join(problems))


def shot_report(db, shot_id):
    rows = db.rows("SELECT s.id, sc.video_id, s.prompt_json::text AS prompt_json, s.footage_asset_id "
                   "FROM shot s JOIN scene sc ON sc.id = s.scene_id WHERE s.id = %(s)s", {"s": shot_id})
    if not rows:
        raise LookupError("Shot not found")
    return rows[0]


def bind(db, shot_id, index, asset_id, clearance_note):
    shot = shot_report(db, shot_id)
    prompt = json.loads(shot["prompt_json"] or "{}")
    items = (prompt.get("assetPlan") or {}).get("assets", [])
    if index < 0 or index >= len(items):
        raise ValueError("Choose a source requirement")
    # Validate IDs at the boundary; reconciliation reports provenance problems before rendering.
    aid = uuid.UUID(asset_id)
    assets = db.rows("SELECT video_id FROM asset WHERE id = %(a)s", {"a": aid})
    if not assets or str(assets[0]["video_id"]) != str(shot["video_id"]):
        raise ValueError("Choose an asset belonging to this video")
    prompt.setdefault("assetBindings", {})[str(index)] = {"assetId": str(aid), "clearanceNote": clearance_note.strip()}
    db.execute("UPDATE shot SET prompt_json = CAST(%(p)s AS jsonb), updated_at = now() WHERE id = %(s)s",
               {"p": json.dumps(prompt), "s": shot_id})

def candidates(db, shot_id):
    """Only this video's assets; no cross-video reuse without an explicit import."""
    shot = shot_report(db, shot_id)
    rows = db.rows(
        "SELECT a.id, a.kind, a.uri_hot, p.provider, p.ai_generated, l.name AS licence, "
        "l.commercial_use FROM asset a LEFT JOIN provenance p ON p.id = a.provenance_id "
        "LEFT JOIN licence l ON l.id = p.licence_id WHERE a.video_id = %(v)s ORDER BY a.created_at DESC, a.id",
        {"v": shot["video_id"]})
    return [{"id": str(r["id"]), "kind": r["kind"],
             "name": (r["uri_hot"] or "").replace("\\", "/").rsplit("/", 1)[-1] or r["kind"],
             "provider": r["provider"], "generated": r["ai_generated"],
             "licence": r["licence"], "commercial": r["commercial_use"]} for r in rows]
def reference_inputs(db, shot):
    """Validated raster assets for a provider that supports reference conditioning."""
    prompt = json.loads(shot["prompt_json"] or "{}")
    result = []
    for index, item in enumerate((prompt.get("assetPlan") or {}).get("assets", [])):
        if item["role"] != "reference":
            continue
        binding = prompt.get("assetBindings", {}).get(str(index), {})
        rows = db.rows("SELECT id, uri_hot, mime_type, sha256 FROM asset WHERE id = %(a)s",
                       {"a": uuid.UUID(binding["assetId"])})
        if not rows:
            raise RuntimeError("Reference asset is missing")
        asset = rows[0]
        digest = asset["sha256"] or ""
        if (asset["mime_type"] not in ("image/png", "image/jpeg", "image/webp")
                or not (asset["uri_hot"] or "").startswith("s3://")
                or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
            raise RuntimeError("Reference needs a stored PNG, JPEG or WebP in media storage with a SHA-256 hash")
        result.append({"assetId": str(asset["id"]), "uri": asset["uri_hot"],
                       "mimeType": asset["mime_type"], "sha256": digest})
    if len(result) > 4:
        raise RuntimeError("At most four selected image references are supported per shot")
    return result

