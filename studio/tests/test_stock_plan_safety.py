"""Explicit footage plans must not silently spend on incompatible fallback pictures."""
import json
import uuid

import pytest

from studio.media.types import StockResult
from studio.production.shot_stage import ShotStage
from studio.tests.pworld import make_deps, seed_video
from studio.tests.test_shot_stage import STOCK, add_shot, stock_stage


def test_stock_miss_holds_before_paid_keyframe_when_final_was_planned(scratch_db):
    video = seed_video(scratch_db, duration=30)
    scene = uuid.uuid4()
    scratch_db.execute("INSERT INTO scene (id, video_id, ord, title) VALUES (%(s)s, %(v)s, 0, 'scene')", {"s": scene, "v": video})
    prompt = {**STOCK, "assetPlan": {"assets": [
        {"kind": "archive", "role": "final", "requirement": "Real archive footage", "rightsCheck": "verify_licence"}]}}
    shot = add_shot(scratch_db, video, 0, prompt, scene)
    stock = stock_stage(scratch_db, True, True, False)
    result = stock.save(video, stock.requests(video)[0], StockResult(False, "no candidates", ["q"], []))
    assert "select footage or revise the plan" in result.summary
    saved = json.loads(ShotStage(make_deps(scratch_db)).shots(video)[0]["prompt_json"])
    assert saved["stockFallback"] == "no candidates"
    with pytest.raises(RuntimeError, match="no planned stock footage was found"):
        ShotStage(make_deps(scratch_db)).keyframe_request(video, None)
    assert shot is not None


@pytest.mark.parametrize("kind", ["owner_asset", "reconstruction"])
def test_unsupported_final_asset_holds_even_before_keyframes(kind):
    from studio.production.source_assets import report
    shot = {"prompt_json": json.dumps({"assetPlan": {"assets": [
        {"kind": kind, "role": "final", "requirement": "Special final", "rightsCheck": "record_provenance"}]}})}
    result = report(None, shot)
    assert not result[0]["ready"] and "no supported production lane" in result[0]["problems"][0]
