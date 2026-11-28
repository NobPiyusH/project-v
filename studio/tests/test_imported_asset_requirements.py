"""Imported requirements and execution methods must stay visible and enforceable."""
import json

import pytest

from studio.agents.types import AssetPlan
from studio.planner import imported
from studio.production.source_assets import require_sources
from studio.tests.pworld import seed_video
from studio.tests.test_camera_and_plan_import import PLAN
from studio.tests.test_shot_stage import db_concept, planned, stage_with, voiced_script


def source_plan(final="generated"):
    return {"assets": [
        {"kind": final, "role": "final", "requirement": "Final picture", "rightsCheck": "record_provenance"},
        {"kind": "owner_asset", "role": "reference", "requirement": "Required design", "rightsCheck": "verify_owner_clearance"},
    ]}


def test_import_without_intent_preserves_asset_plan_and_blocks_missing_source(scratch_db):
    doc = json.loads(json.dumps(PLAN))
    doc["scenes"][0]["beats"][0]["assetPlan"] = source_plan()
    plan = imported.parse(doc)
    shot = plan.shot_plan().shots[0]
    assert shot.intent is None and shot.assetPlan is not None
    video = seed_video(scratch_db, duration=30)
    db_concept(scratch_db, video)
    voiced_script(scratch_db, video, [4.0])
    planned_shot = planned(0, 0, 4, assetPlan=shot.assetPlan)
    stage, _ = stage_with(scratch_db, [planned_shot])
    stage.shot_plan(video, None)
    saved = json.loads(stage.shots(video)[0]["prompt_json"])
    assert saved["assetPlan"]["assets"][1]["requirement"] == "Required design"
    with pytest.raises(RuntimeError, match="Required design"):
        require_sources(scratch_db, video)


@pytest.mark.parametrize("kind", ["archive", "owner_asset", "reconstruction", "diagram"])
def test_import_rejects_final_method_that_is_not_a_generated_video(kind):
    doc = json.loads(json.dumps(PLAN))
    doc["scenes"][0]["beats"][0]["assetPlan"] = source_plan(kind)
    with pytest.raises(ValueError, match="does not match its ai_video lane"):
        imported.parse(doc)


def test_explicit_stock_and_diagram_finals_still_validate():
    for lane, kind in [("stock", "archive"), ("stock", "licensed_footage"), ("diagram", "diagram"), ("ai_video", "generated")]:
        assert AssetPlan.model_validate(source_plan(kind)).problem(lane) is None
