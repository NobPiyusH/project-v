"""Selected references reach the image request; no external provider is called."""
import hashlib
import io
import json
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from studio.assets.asset_store import LICENCE_OWN_RENDER, AssetStore, NewAsset
from studio.assets.cache import keyframe_key
from studio.media.types import KeyframeRequest
from studio.media.wire import from_json, to_json
from studio.production.records import ImagePolicy
from studio.production.shot_stage import ShotStage
from studio.tests.pworld import make_deps, seed_video
from studio.tests.test_shot_stage import seeded_shots


def png():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(out, format="PNG")
    return out.getvalue()


def prepare(db):
    video = seed_video(db)
    shot = seeded_shots(db, video, ["hero"])[0]
    asset = AssetStore(db).create(NewAsset(video, "image", "s3://test/owned.png", "image/png", 8, 8, None,
                                          "owner", None, None, None, LICENCE_OWN_RENDER, False))
    digest = hashlib.sha256(png()).hexdigest()
    db.execute("UPDATE asset SET sha256 = %(h)s WHERE id = %(a)s", {"h": digest, "a": asset})
    db.execute("UPDATE shot SET prompt_json = prompt_json || CAST(%(p)s AS jsonb) WHERE id = %(s)s", {
        "s": shot, "p": json.dumps({"assetPlan": {"assets": [
            {"role": "reference", "kind": "owner_asset", "rightsCheck": "verify_owner_clearance", "requirement": "Owned reference"}]},
            "assetBindings": {"0": {"assetId": str(asset), "clearanceNote": "Test fixture"}}})})
    return video, shot, asset


def test_selected_reference_roundtrips_and_invalidates_cache(scratch_db):
    video, shot, asset = prepare(scratch_db)
    stage = ShotStage(make_deps(scratch_db))
    request = stage.shot_keyframe_request(video, [shot], None, ImagePolicy.PREMIUM)
    reference = request.jobs[0].reference_assets[0]
    assert reference["assetId"] == str(asset)
    assert reference["uri"] == "s3://test/owned.png"
    assert reference["sha256"] == hashlib.sha256(png()).hexdigest()
    restored = from_json(KeyframeRequest, to_json(request))
    assert restored.jobs[0].reference_assets == request.jobs[0].reference_assets
    key = keyframe_key(request.jobs[0], "image")
    request.jobs[0].reference_assets[0]["sha256"] = "a" * 64
    assert keyframe_key(request.jobs[0], "image") != key
    request.jobs[0].reference_assets = None
    assert keyframe_key(request.jobs[0], "image") != key


def test_reference_is_held_for_a_provider_that_cannot_consume_it(scratch_db):
    video, shot, _ = prepare(scratch_db)
    stage = ShotStage(make_deps(scratch_db))
    with pytest.raises(RuntimeError, match="require the Gemini"):
        stage.shot_keyframe_request(video, [shot], None, ImagePolicy.FREE)


def test_reference_without_content_hash_is_held(scratch_db):
    video, shot, asset = prepare(scratch_db)
    scratch_db.execute("UPDATE asset SET sha256 = NULL WHERE id = %(a)s", {"a": asset})
    with pytest.raises(RuntimeError, match="SHA-256"):
        ShotStage(make_deps(scratch_db)).shot_keyframe_request(video, [shot], None, ImagePolicy.PREMIUM)


@pytest.mark.parametrize("corrupt", [False, True])
def test_worker_sends_selected_bytes_and_fails_before_provider_on_hash_mismatch(monkeypatch, corrupt):
    from workers.activities import keyframes as worker
    data = png()
    calls = []
    monkeypatch.setattr(worker, "get_bytes", lambda uri: data)
    monkeypatch.setattr(worker, "_references", lambda query: pytest.fail("Selected sources must not be replaced by search"))
    def generate(**kwargs):
        calls.append(kwargs)
        return NS(candidates=[NS(content=NS(parts=[NS(inline_data=NS(mime_type="image/png", data=b"output"))]))])
    monkeypatch.setattr(worker, "gemini", lambda: NS(models=NS(generate_content=generate)))
    monkeypatch.setattr(worker, "with_models", lambda model, fn, **kw: (model, fn(model)))
    monkeypatch.setattr(worker, "put_bytes", lambda *args: "s3://test/result.png")
    monkeypatch.setattr(worker, "usage_dict", lambda response: {})
    reference = {"assetId": "owned-1", "uri": "s3://test/owned.png", "mimeType": "image/png",
                 "sha256": "0" * 64 if corrupt else hashlib.sha256(data).hexdigest()}
    req = {"videoId": "video", "geminiImageModel": "test-image"}
    job = {"shotId": "shot", "attempt": 1, "prompt": "Hold the composition", "referenceAssets": [reference]}
    if corrupt:
        with pytest.raises(RuntimeError, match="content hash"):
            worker._nano_banana(req, job)
        assert calls == []
    else:
        result = worker._nano_banana(req, job)
        assert calls[0]["contents"][0].inline_data.data == data
        assert calls[0]["contents"][0].inline_data.mime_type == "image/png"
        assert "owned-1" in result["references"][0]
