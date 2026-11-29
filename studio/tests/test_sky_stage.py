"""SKY_LAYER (studio/production/sky_stage.py) on a scratch Postgres: which shots get a plate, the saved composite keeps the original clip with
provenance, a re-run starts from the original, and the plan check on skyPlate paths. The composite itself: workers/tests/test_sky_layer_activity.py."""

import json
import uuid

from studio.assets.asset_store import NewAsset
from studio.config import REPO_ROOT
from studio.production.sky_stage import MODEL, SkyLayerStage, plate_problem
from studio.tests.pworld import make_deps, scalar, seed_video


def _world(db, tmp_plate):
    video = seed_video(db, status="RUNNING")
    deps = make_deps(db)
    scene = uuid.uuid4()
    db.execute("INSERT INTO scene (id, video_id, ord, title) VALUES (%(s)s, %(v)s, 0, 'S')", {"s": scene, "v": video})
    shots, clips = [], []
    for i, prompt in enumerate(({"keyframePrompt": "a street", "skyPlate": tmp_plate}, {"keyframePrompt": "a dog"})):
        shot = uuid.uuid4()
        db.execute("INSERT INTO shot (id, scene_id, ord, duration_target_sec, description, prompt_json) VALUES (%(id)s, %(sc)s, %(o)s, 5, 'x', "
                   "CAST(%(p)s AS jsonb))", {"id": shot, "sc": scene, "o": i, "p": json.dumps(prompt)})
        clip = deps.assets.create(NewAsset(video, "video", f"s3://b/c{i}.mp4", "video/mp4", 720, 1280, 5.0, "pod", "wan", None, None, None, True))
        db.execute("UPDATE asset SET shot_id = %(s)s, clip_kind = 'draft', fps = 16 WHERE id = %(a)s", {"s": shot, "a": clip})
        db.execute("UPDATE shot SET draft_clip_asset_id = %(a)s WHERE id = %(s)s", {"a": clip, "s": shot})
        shots.append(shot)
        clips.append(clip)
    return video, deps, shots, clips


def _done(req):
    return {"results": [{"shotId": j["shotId"], "clipAssetId": j["clipAssetId"], "videoUri": "s3://b/sky.mp4", "width": 720, "height": 1280,
                         "fps": 16, "durationSec": 5.0, "plateSha256": "ab"} for j in req["jobs"]]}


def test_only_shots_with_a_plate_are_composited_and_the_original_is_kept(scratch_db):
    db = scratch_db
    video, deps, shots, clips = _world(db, "E:/project-data/plates/ring.png")
    stage = SkyLayerStage(deps)
    assert stage.request(video, "final") == {"skip": "No sky plates in this plan."}, "no final clips yet"
    req = stage.request(video, "draft")
    assert [j["shotId"] for j in req["jobs"]] == [str(shots[0])] and req["jobs"][0]["clipAssetId"] == str(clips[0])
    assert req["jobs"][0]["shotNumber"] == 1 and req["jobs"][0]["platePath"] == "E:/project-data/plates/ring.png"
    r = stage.save(video, req, _done(req))
    assert "shot #1" in r.summary and "kept" in r.summary
    active = scalar(db, "SELECT draft_clip_asset_id FROM shot WHERE id = %(s)s", s=shots[0])
    row = db.rows("SELECT a.clip_kind, a.derived_from, a.shot_id, p.model, p.ai_generated FROM asset a JOIN provenance p ON p.id = a.provenance_id "
                  "WHERE a.id = %(a)s", {"a": active})[0]
    assert active != clips[0] and row["derived_from"] == clips[0] and row["clip_kind"] == "draft" and row["shot_id"] == shots[0]
    assert row["model"] == MODEL and row["ai_generated"] is True
    assert scalar(db, "SELECT draft_clip_asset_id FROM shot WHERE id = %(s)s", s=shots[1]) == clips[1], "a shot without a plate is untouched"
    again = stage.request(video, "draft")
    assert again["jobs"][0]["clipAssetId"] == str(clips[0]) and again["jobs"][0]["clipUri"] == "s3://b/c0.mp4", "a re-run starts from the original"
    assert stage.request(video, "draft", [shots[1]]) == {"skip": "No sky plates in this plan."}, "a partial batch only covers its own shots"


def test_plate_paths_must_be_existing_pngs_under_project_data_or_the_repo(tmp_path):
    assert "must be a .png" in plate_problem("E:/project-data/x.jpg")
    assert "under E:" in plate_problem(str(tmp_path / "x.png"))
    assert "does not exist" in plate_problem(str(REPO_ROOT / "nope-zz.png"))
    tracked = next(iter(sorted(REPO_ROOT.glob("docs/**/*.png"))), None)
    assert tracked is None or plate_problem(str(tracked)) is None
    assert plate_problem("") == "skyPlate is empty"


def test_a_plan_beat_carries_its_sky_plate_to_the_shot_and_a_bad_path_is_refused(tmp_path, monkeypatch):
    import pytest
    from PIL import Image

    from studio.planner import imported
    from studio.production import sky_stage

    doc = json.loads((REPO_ROOT / "docs/shorts/moon-10x-closer-plan.json").read_text(encoding="utf-8"))
    doc["scenes"][0]["beats"][0]["skyPlate"] = "C:/Windows/sky.png"
    with pytest.raises(ValueError, match="skyPlate must be under"):
        imported.parse(doc)
    plate = tmp_path / "ring.png"
    Image.new("RGB", (8, 8)).save(plate)
    monkeypatch.setattr(sky_stage, "PLATE_ROOTS", (tmp_path,))
    doc["scenes"][0]["beats"][0]["skyPlate"] = str(plate)
    assert imported.parse(doc).shot_plan().shots[0].skyPlate == str(plate)
