import json
import uuid

import pytest

from studio.production.source_assets import bind, report, require_sources

VIDEO, SHOT, ASSET = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def shot(role="reference", kind="archive", rights="verify_public_domain"):
    return {"id": SHOT, "ord": 0, "video_id": VIDEO, "footage_asset_id": ASSET,
            "prompt_json": json.dumps({"assetPlan": {"assets": [
                {"role": role, "kind": kind, "rightsCheck": rights, "requirement": "Original room photo"}
            ]}, "assetBindings": {"0": {"assetId": str(ASSET), "clearanceNote": "Owner archive release"}}})}


class Db:
    def __init__(self, s=None, **changes):
        self.shot = s or shot()
        self.asset = {"id": ASSET, "video_id": VIDEO, "uri_hot": "s3://assets/photo.png",
                      "provenance_id": uuid.uuid4(), "commercial_use": True, "ai_generated": False,
                      "source_url": "https://archive.example/photo", "attribution_required": False,
                      "attribution_text": None, "credit_required": False, **changes}
        self.writes = []

    def rows(self, sql, args):
        return [self.shot] if "FROM shot" in sql else [self.asset]

    def execute(self, sql, args):
        self.writes.append(args)


def test_recorded_source_with_provenance_is_ready():
    assert report(Db(), shot())[0]["ready"]


@pytest.mark.parametrize("changes,reason", [
    ({"video_id": uuid.uuid4()}, "another video"),
    ({"commercial_use": False}, "disallowed"),
    ({"provenance_id": None}, "provenance"),
    ({"ai_generated": True}, "non-generated"),
    ({"source_url": None}, "source URL"),
    ({"attribution_required": True}, "attribution"),
    ({"credit_required": True}, "attribution"),
    ({"credit_required": True, "attribution_text": "   "}, "attribution"),
])
def test_gate_refuses_incomplete_or_wrong_source(changes, reason):
    with pytest.raises(RuntimeError, match=reason):
        require_sources(Db(**changes), VIDEO)


def test_missing_binding_and_clearance_are_not_ready():
    s = shot()
    p = json.loads(s["prompt_json"])
    p["assetBindings"] = {}
    s["prompt_json"] = json.dumps(p)
    assert not report(Db(), s)[0]["ready"]
    s = shot()
    p = json.loads(s["prompt_json"])
    p["assetBindings"]["0"]["clearanceNote"] = ""
    s["prompt_json"] = json.dumps(p)
    assert "clearance evidence" in str(report(Db(), s))


def test_unsupported_control_is_held_even_if_source_exists():
    s = shot(role="control")
    assert "no supported renderer" in str(report(Db(), s))


def test_generated_final_and_legacy_shots_do_not_block():
    assert report(Db(), shot(role="final", kind="generated")) == []
    s = shot()
    s["prompt_json"] = "{}"
    assert report(Db(), s, clips=True) == []


def test_binding_rejects_cross_video_asset_without_writing():
    db = Db(video_id=uuid.uuid4())
    with pytest.raises(ValueError, match="belonging to this video"):
        bind(db, SHOT, 0, str(ASSET), "release")
    assert db.writes == []


def test_binding_preserves_plan_and_records_clearance():
    db = Db()
    bind(db, SHOT, 0, str(ASSET), "release")
    saved = json.loads(db.writes[0]["p"])
    assert saved["assetPlan"]["assets"][0]["kind"] == "archive"
    assert saved["assetBindings"]["0"]["clearanceNote"] == "release"


def test_changing_footage_invalidates_old_clearance():
    s = shot(role="final")
    p = json.loads(s["prompt_json"])
    p["assetBindings"]["0"]["assetId"] = str(uuid.uuid4())
    s["prompt_json"] = json.dumps(p)
    assert "clearance evidence" in str(report(Db(), s, clips=True))
