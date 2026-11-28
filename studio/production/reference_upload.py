"""Import an owner-cleared raster reference into media storage and attach it atomically."""
from __future__ import annotations

import hashlib
import io
import json
import re
import uuid

from PIL import Image, UnidentifiedImageError

from studio.assets.asset_store import AssetStore, NewAsset
from studio.assets.media_urls import MediaUrls
from studio.production.source_assets import bind, shot_report

MAX_BYTES = 20 * 1024 * 1024
OWNER_LICENCE = uuid.uuid5(uuid.NAMESPACE_URL, "cinestack:owner-cleared-reference")


def upload(db, settings, shot_id, index, data, filename, note, generated, storage=None):
    shot = shot_report(db, shot_id)
    items = (json.loads(shot["prompt_json"] or "{}").get("assetPlan") or {}).get("assets", [])
    if (index < 0 or index >= len(items) or items[index]["role"] != "reference"
            or items[index]["kind"] not in ("owner_asset", "generated")):
        raise ValueError("Upload is available for owner or generated image reference requirements")
    if not note.strip() or len(note) > 2000:
        raise ValueError("Provide clearance evidence of 1 to 2000 characters")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Reference must be between 1 byte and 20 MB")
    try:
        with Image.open(io.BytesIO(data)) as image:
            fmt, width, height = image.format, image.width, image.height
            if fmt not in ("PNG", "JPEG", "WEBP") or width * height > 36_000_000:
                raise ValueError("Use PNG, JPEG or WebP, at most 36 megapixels")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Use a single-frame reference image")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Reference is not a valid supported image") from exc
    mime, extension = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}[fmt]
    name = re.sub(r"[^a-zA-Z0-9._-]", "_", filename.replace("\\", "/").rsplit("/", 1)[-1])[:80]
    name = (name.rsplit(".", 1)[0] or "reference") + extension
    key = f"videos/{shot['video_id']}/references/{uuid.uuid4().hex}-{name}"
    store = storage or MediaUrls(settings)
    uri = store.put_reference(settings.s3_bucket, key, data, mime)
    try:
        with db.transaction():
            db.execute(
                "INSERT INTO licence (id, name, commercial_use, attribution_required, notes) "
                "VALUES (%(i)s, 'Owner supplied (clearance attested)', true, false, "
                "'Commercial permission attested by the uploader; see asset provenance and binding') "
                "ON CONFLICT (id) DO NOTHING", {"i": OWNER_LICENCE})
            asset_id = AssetStore(db).create(NewAsset(
                shot["video_id"], "image", uri, mime, width, height, None, "owner_upload", None,
                f"Uploaded reference {name}. Clearance evidence: {note.strip()}", None, OWNER_LICENCE, generated))
            digest = hashlib.sha256(data).hexdigest()
            db.execute("UPDATE asset SET sha256 = %(h)s WHERE id = %(a)s", {"h": digest, "a": asset_id})
            bind(db, shot_id, index, str(asset_id), note)
    except Exception:
        # Only the unique object created by this request is eligible for cleanup.
        try:
            store.delete_reference(settings.s3_bucket, key)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("Reference database save failed; unregistered uploaded object needs cleanup: %s", key)
        raise
    return {"assetId": str(asset_id), "sha256": digest, "name": name, "width": width, "height": height}
