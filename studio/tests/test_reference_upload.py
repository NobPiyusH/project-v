"""Reference import API: real database, fake object storage, no paid services."""
import hashlib
import io
import json

import pytest
from PIL import Image

from studio.production import reference_upload
from studio.production.source_assets import reference_inputs, shot_report
from studio.tests.pworld import seed_video
from studio.tests.test_video_api import a, with_shots  # noqa: F401


class Storage:
    def __init__(self):
        self.objects = {}
        self.deleted = []

    def put_reference(self, bucket, key, data, mime):
        uri = f"s3://{bucket}/{key}"
        self.objects[uri] = data
        return uri

    def delete_reference(self, bucket, key):
        self.deleted.append(f"s3://{bucket}/{key}")
        self.objects.pop(f"s3://{bucket}/{key}", None)


@pytest.fixture
def upload_case(a, monkeypatch):  # noqa: F811
    from studio.provider import caps
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    plan = {"assets": [{"kind": "owner_asset", "role": "reference",
                       "requirement": "Owned test picture", "rightsCheck": "verify_owner_clearance"}]}
    a.db.execute("UPDATE shot SET prompt_json = prompt_json || CAST(%(p)s AS jsonb) WHERE id = %(s)s",
                 {"s": shot, "p": json.dumps({"assetPlan": plan})})
    storage = Storage()
    monkeypatch.setattr(reference_upload, "MediaUrls", lambda settings: storage)
    output = io.BytesIO()
    Image.new("RGB", (24, 32), "green").save(output, format="PNG")
    yield a, video, shot, storage, output.getvalue()
    caps.configure(None)


def headers(**kw):
    return {"X-Reference-Cleared": "yes", "X-Reference-Origin": "non-generated",
            "X-Reference-Name": "my-reference.png", "X-Reference-Clearance": "Created by me for this test", **kw}


def test_upload_attaches_hashed_reference_with_provenance(upload_case):
    ctx, video, shot, storage, data = upload_case
    r = ctx.c.post(f"/api/shots/{shot}/sources/0/upload", content=data, headers=headers())
    assert r.status_code == 201, r.text
    result = r.json()
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    status = ctx.c.get(f"/api/shots/{shot}/sources").json()[0]
    assert status["ready"] and status["binding"]["assetId"] == result["assetId"]
    refs = reference_inputs(ctx.db, shot_report(ctx.db, shot))
    assert storage.objects[refs[0]["uri"]] == data
    assert refs[0]["sha256"] == result["sha256"]
    candidates = ctx.c.get(f"/api/shots/{shot}/source-candidates").json()
    candidate = next(c for c in candidates if c["id"] == result["assetId"])
    assert candidate["provider"] == "owner_upload" and candidate["generated"] is False and candidate["commercial"] is True
    assert ctx.db.rows("SELECT count(*) AS n FROM cost_entry WHERE video_id = %(v)s", {"v": video})[0]["n"] == 0


@pytest.mark.parametrize("changes,data", [
    ({"X-Reference-Cleared": "no"}, None),
    ({"X-Reference-Origin": "unknown"}, None),
    ({"X-Reference-Clearance": ""}, None),
    ({}, b"not an image"),
    ({}, b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'),
])
def test_invalid_upload_never_writes_storage(upload_case, changes, data):
    ctx, _, shot, storage, valid = upload_case
    r = ctx.c.post(f"/api/shots/{shot}/sources/0/upload", content=valid if data is None else data, headers=headers(**changes))
    assert r.status_code == 400, r.text
    assert storage.objects == {}


def test_request_size_limit(upload_case, monkeypatch):
    ctx, _, shot, storage, _ = upload_case
    monkeypatch.setattr(reference_upload, "MAX_BYTES", 8)
    r = ctx.c.post(f"/api/shots/{shot}/sources/0/upload", content=b"x" * 9, headers=headers())
    assert r.status_code == 413 and storage.objects == {}


def test_generated_origin_is_preserved(upload_case):
    ctx, _, shot, _, data = upload_case
    r = ctx.c.post(f"/api/shots/{shot}/sources/0/upload", content=data,
                 headers=headers(**{"X-Reference-Origin": "generated"}))
    assert r.status_code == 201
    candidate = next(c for c in ctx.c.get(f"/api/shots/{shot}/source-candidates").json() if c["id"] == r.json()["assetId"])
    assert candidate["generated"] is True


def test_database_failure_removes_only_new_object(upload_case, monkeypatch):
    ctx, _, shot, storage, data = upload_case
    execute = ctx.db.execute
    def fail_hash(sql, params=None):
        if sql.startswith("UPDATE asset SET sha256"):
            raise RuntimeError("test database failure")
        return execute(sql, params)
    monkeypatch.setattr(ctx.db, "execute", fail_hash)
    r = ctx.c.post(f"/api/shots/{shot}/sources/0/upload", content=data, headers=headers())
    assert r.status_code == 409
    assert storage.objects == {} and len(storage.deleted) == 1
    assert ctx.c.get(f"/api/shots/{shot}/sources").json()[0]["ready"] is False
