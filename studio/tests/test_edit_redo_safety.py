# ruff: noqa: F811 - `a` is the shared app fixture, imported from test_video_api
"""Edit and redo safety (owner approved 29 Nov 2026): version stamp on edits and redos, one ID per paid attempt, a quote that matches the
exact job, the provider actually used, rejected takes and cost per accepted second. Scratch Postgres, fake gateway and fake media: nothing is
spent, no pod, no account."""

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")

from studio.tests.pworld import seed_video  # noqa: E402
from studio.tests.test_video_api import a, with_shots  # noqa: E402, F401 - the app fixture
from studio.video.attempts import Attempts  # noqa: E402


def rev_of(a, video):
    return a.c.get(f"/api/videos/{video}/production").json()["revision"]


def redo_starts(a):
    return [s for s in a.gw.started if s[0] == "ShotRedoWorkflowPy"]


def image_providers(db):
    """The two keyframe routes the router chooses between (the shared scratch world registers them for Dream only)."""
    from studio.tests.dworld import provider
    provider(db, "modal_zimage", ["image.dream", "image.keyframe.standard", "image.keyframe.hero"])
    provider(db, "gemini_image", ["image.keyframe.standard", "image.keyframe.hero"], "api", '{"quality":8,"budget":"gemini"}')


def attempt(a, attempt_id):
    return a.db.rows("SELECT * FROM paid_attempt WHERE id = %(i)s", {"i": uuid.UUID(str(attempt_id))})[0]


# ---- 1. version stamp

def test_a_stale_line_edit_gets_409_with_the_current_text_and_changes_nothing(a):
    video = seed_video(a.db)
    with_shots(a.db, video)
    rev = rev_of(a, video)
    url = f"/api/videos/{video}/script/lines/0"
    first = a.c.put(url, json={"text": "First edit.", "spoken": True, "revision": rev})
    assert first.status_code == 200 and first.json()["revision"] == rev + 1 and first.json()["text"] == "First edit."
    stale = a.c.put(url, json={"text": "Second edit from an old tab.", "spoken": True, "revision": rev})
    assert stale.status_code == 409
    body = stale.json()
    assert body["error"] == "revision_conflict" and body["revision"] == rev + 1 and body["basedOn"] == rev
    assert body["current"]["lines"] == [{"index": 0, "text": "First edit.", "spoken": True}]
    assert a.v.voice.latest_script(video).lines[0].text == "First edit.", "the stale edit was rolled back"
    assert rev_of(a, video) == rev + 1
    old_page = a.c.put(url, json={"text": "From a page that sends no revision.", "spoken": True})
    assert old_page.status_code == 200 and old_page.json()["revision"] == rev + 2, "missing revision: logged, still allowed"


def test_a_stale_shot_prompt_edit_and_a_stale_redo_are_refused_before_anything_starts(a):
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    rev = rev_of(a, video)
    ok = a.c.put(f"/api/shots/{shot}/prompt", json={"keyframePrompt": "a pink pier at dawn", "revision": rev})
    assert ok.status_code == 200 and ok.json()["revision"] == rev + 1
    stale = a.c.put(f"/api/shots/{shot}/prompt", json={"keyframePrompt": "a grey pier", "revision": rev})
    assert stale.status_code == 409 and stale.json()["current"]["shots"][0]["keyframePrompt"] == "a pink pier at dawn"
    before = len(a.gw.started)
    for url, body in ((f"/api/videos/{video}/shots/redo", {"shotIds": [str(shot)], "policy": "FREE"}),
                      (f"/api/videos/{video}/clips/redo", {"shotIds": [str(shot)], "kind": "draft"}),
                      (f"/api/videos/{video}/script/lines/redo", {"lines": [0]})):
        r = a.c.post(url, json={**body, "revision": rev})
        assert r.status_code == 409 and r.json()["error"] == "revision_conflict", url
    assert len(a.gw.started) == before and not a.db.rows("SELECT 1 FROM paid_attempt WHERE video_id = %(v)s", {"v": video}), "nothing dispatched, no attempt written"


# ---- 2. one ID per paid attempt

def test_double_click_dropped_response_and_refresh_reconnect_to_one_attempt(a):
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    rev = rev_of(a, video)
    url = f"/api/videos/{video}/shots/redo"
    body = {"shotIds": [str(shot)], "policy": "FREE", "revision": rev, "notes": "darker"}
    first, second = a.c.post(url, json=body).json(), a.c.post(url, json=body).json()  # double click
    assert first["attemptId"] == second["attemptId"] and second["reconnected"] is True and first["reconnected"] is False
    assert len(redo_starts(a)) == 1, "one workflow, one bill"
    stamp = redo_starts(a)[0][2]["stamp"]
    assert stamp == {"attemptId": first["attemptId"], "revision": rev, "kind": "shot", "quoteHash": None}
    assert redo_starts(a)[0][1] == first["workflowId"] and first["attemptId"] in first["workflowId"]

    # a refresh while it runs: the page lists the attempt, and asking again joins it
    Attempts(a.db).running(first["attemptId"], "modal_zimage", None, None)
    listed = a.c.get(f"/api/videos/{video}/attempts").json()
    assert listed[0]["id"] == first["attemptId"] and listed[0]["status"] == "RUNNING"
    assert a.c.post(url, json=body).json()["attemptId"] == first["attemptId"] and len(redo_starts(a)) == 1

    # it finishes; a deliberate new take is a new attempt linked to the same shot
    Attempts(a.db).finish(first["attemptId"], "SUCCEEDED", "modal_zimage:z", None)
    keyed = {**body, "idempotencyKey": "click-2"}
    new = a.c.post(url, json=keyed).json()
    assert new["attemptId"] != first["attemptId"] and new["take"] == first["take"] + 1 and len(redo_starts(a)) == 2
    # its response is dropped: the page retries with the same key and gets the same attempt, even once it has finished
    Attempts(a.db).finish(new["attemptId"], "SUCCEEDED", "modal_zimage:z", None)
    retry = a.c.post(url, json=keyed).json()
    assert retry["attemptId"] == new["attemptId"] and retry["reconnected"] is True and len(redo_starts(a)) == 2
    rows = a.db.rows("SELECT target_ids, take FROM paid_attempt WHERE video_id = %(v)s ORDER BY take", {"v": video})
    assert [r["take"] for r in rows] == [1, 2] and all(r["target_ids"] == [str(shot)] for r in rows)


def test_a_failed_start_frees_the_slot(a):
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)

    class Down:
        def start(self, *args):
            raise RuntimeError("Temporal is down")

    a.v.videos.gateway = Down()
    body = {"shotIds": [str(shot)], "policy": "FREE", "revision": rev_of(a, video)}
    assert a.c.post(f"/api/videos/{video}/shots/redo", json=body).status_code == 409
    assert a.db.rows("SELECT status FROM paid_attempt WHERE video_id = %(v)s", {"v": video})[0]["status"] == "FAILED"
    a.v.videos.gateway = a.gw
    assert a.c.post(f"/api/videos/{video}/shots/redo", json=body).json()["reconnected"] is False


# ---- 3. the quote matches the exact job; the worker gets exactly the saved revision

def test_the_worker_gets_exactly_the_saved_revision_and_the_quoted_job(a):
    image_providers(a.db)
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    rev = a.c.put(f"/api/shots/{shot}/prompt", json={"keyframePrompt": "a pink pier at dawn", "revision": rev_of(a, video)}).json()["revision"]
    est = a.c.post(f"/api/videos/{video}/shots/estimate", json={"shotIds": [str(shot)], "policy": "FREE"}).json()
    p = est["quote"]["jobs"][0]["provider"]  # whatever the router picks now (Z-Image is out while its GPU cap is 0)
    assert est["revision"] == rev and p in ("modal_zimage", "gemini_api") and est["quoteHash"]
    started = a.c.post(f"/api/videos/{video}/shots/redo",
                       json={"shotIds": [str(shot)], "policy": "FREE", "revision": rev, "quoteHash": est["quoteHash"]}).json()
    payload = redo_starts(a)[-1][2]
    req = a.v.control.shot_keyframe_request(str(video), payload["shotIds"], payload["ownerNotes"], payload["policy"], payload["stamp"])
    assert req["revision"] == rev and req["attemptId"] == started["attemptId"] and req["quoteHash"] == est["quoteHash"]
    assert "a pink pier at dawn" in req["jobs"][0]["prompt"], "the saved text, not the plan's original"
    row = attempt(a, started["attemptId"])
    assert row["status"] == "RUNNING" and row["provider_requested"] == p and row["quote_hash"] == est["quoteHash"]

    # 4. the provider that really answered is logged on the attempt, the routing rows and the cost rows
    result = {"results": [{"shotId": str(shot), "uri": "s3://b/new.png", "provider": p, "model": "m-1",
                           "providerJobId": "job-77"}], "modalGpuSeconds": 12.0}
    a.v.control.save_keyframes(str(video), req, result)
    a.v.control.finish_attempt(str(video), payload["stamp"], req, result, None)
    row = attempt(a, started["attemptId"])
    assert row["status"] == "SUCCEEDED" and row["provider_used"] == f"{p}:m-1" and row["provider_job_id"] == "job-77"
    routed = a.db.rows("SELECT chosen_provider_id, provider_used FROM routing_decision WHERE video_id = %(v)s AND stage = 'KEYFRAMES'",
                       {"v": video})
    assert routed and all(r["provider_used"] == f"{p}:m-1" for r in routed)
    costs = a.db.rows("SELECT provider_id, provider_requested, attempt_id FROM cost_entry WHERE video_id = %(v)s", {"v": video})
    assert costs and all(c["attempt_id"] == row["id"] and c["provider_requested"] == p for c in costs)


def test_a_changed_cost_field_or_revision_invalidates_the_run_before_anything_is_spent(a, monkeypatch):
    from temporalio.exceptions import ApplicationError
    image_providers(a.db)
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    rev = rev_of(a, video)
    est = a.c.post(f"/api/videos/{video}/shots/estimate", json={"shotIds": [str(shot)], "policy": "PREMIUM"}).json()
    assert est["quote"]["jobs"][0]["provider"] == "gemini_api"
    started = a.c.post(f"/api/videos/{video}/shots/redo",
                       json={"shotIds": [str(shot)], "policy": "PREMIUM", "revision": rev, "quoteHash": est["quoteHash"]}).json()
    payload = redo_starts(a)[-1][2]
    monkeypatch.setattr(a.v.shots, "router", None)  # the route changes after the estimate (here: the router is gone, Z-Image by rule)
    monkeypatch.setattr(a.v.shots, "route_keyframes", lambda *args, **kw: "modal_zimage")
    with pytest.raises(ApplicationError) as e:  # the owner saw a Gemini price; the job would now run on another provider
        a.v.control.shot_keyframe_request(str(video), payload["shotIds"], None, "PREMIUM", payload["stamp"])
    assert e.value.type == "QuoteChanged" and e.value.non_retryable
    assert attempt(a, started["attemptId"])["status"] == "FAILED"

    started = a.c.post(f"/api/videos/{video}/shots/redo", json={"shotIds": [str(shot)], "policy": "FREE", "revision": rev}).json()
    payload = redo_starts(a)[-1][2]
    a.c.put(f"/api/shots/{shot}/prompt", json={"keyframePrompt": "edited after the redo was asked", "revision": rev})
    with pytest.raises(ApplicationError) as e:
        a.v.control.shot_keyframe_request(str(video), payload["shotIds"], None, "FREE", payload["stamp"])
    assert e.value.type == "RevisionConflict" and attempt(a, started["attemptId"])["status"] == "FAILED"
    assert not a.db.rows("SELECT 1 FROM cost_entry WHERE video_id = %(v)s", {"v": video}), "Rs 0"


def test_the_clip_quote_covers_the_picture_it_animates(a, monkeypatch):
    from temporalio.exceptions import ApplicationError

    from studio.tests.dworld import asset
    video = seed_video(a.db)
    shot, _, _ = with_shots(a.db, video)
    monkeypatch.setattr(a.v.video.d.budget, "require_gpu", lambda *args, **kw: None)  # no GPU cap in the scratch world; nothing runs
    monkeypatch.setattr(a.v.video, "router", None)  # the configured clip provider (the scratch world registers no video router entries)
    rev = rev_of(a, video)
    est = a.c.get(f"/api/videos/{video}/clips/estimate?kind=draft&shotIds={shot}").json()
    assert est["revision"] == rev and est["quoteHash"]
    body = {"shotIds": [str(shot)], "kind": "draft", "revision": rev, "quoteHash": est["quoteHash"]}
    first = a.c.post(f"/api/videos/{video}/clips/redo", json=body).json()
    payload = [s for s in a.gw.started if s[0] == "ClipRedoWorkflowPy"][-1][2]
    req = a.v.control.clip_request(str(video), "draft", payload["shotIds"], payload["stamp"])
    assert req["revision"] == rev and req["attemptId"] == first["attemptId"] and req["quoteHash"] == est["quoteHash"]
    a.v.control.finish_attempt(str(video), payload["stamp"], None, None, "test over")

    # a new picture is chosen for the shot after the estimate: the old quote no longer matches the job
    other = asset(a.db, "s3://b/other.png")
    a.db.execute("UPDATE asset SET shot_id = %(s)s WHERE id = %(a)s", {"s": shot, "a": other})
    a.db.execute("UPDATE shot SET keyframe_asset_id = %(a)s WHERE id = %(s)s", {"s": shot, "a": other})
    second = a.c.post(f"/api/videos/{video}/clips/redo", json={**body, "idempotencyKey": "after-new-picture"}).json()
    payload = [s for s in a.gw.started if s[0] == "ClipRedoWorkflowPy"][-1][2]
    with pytest.raises(ApplicationError) as e:
        a.v.control.clip_request(str(video), "draft", payload["shotIds"], payload["stamp"])
    assert e.value.type == "QuoteChanged" and attempt(a, second["attemptId"])["status"] == "FAILED"


# ---- 5. rejected takes and cost per accepted second

def test_rejected_takes_are_kept_with_their_reason_and_cost_per_accepted_second(a):
    video = seed_video(a.db)
    shot, img, clip = with_shots(a.db, video)
    a.c.post(f"/api/videos/{video}/shots/redo", json={"shotIds": [str(shot)], "policy": "FREE", "notes": "too dark", "revision": rev_of(a, video)})
    assert a.c.post(f"/api/videos/{video}/takes/reject", json={"kind": "clip", "shotId": str(shot)}).status_code == 409, "a reason is required"
    assert a.c.post(f"/api/videos/{video}/takes/reject",
                    json={"kind": "clip", "shotId": str(shot), "assetId": str(clip), "reason": "jittery motion"}).status_code == 200
    rejected = a.c.get(f"/api/videos/{video}/takes/rejected").json()
    assert {(r["kind"], r["reason"]) for r in rejected} == {("image", "too dark"), ("clip", "jittery motion")}
    assert next(r for r in rejected if r["kind"] == "image")["asset_id"] == str(img)
    a.db.execute("UPDATE asset SET duration_sec = 3 WHERE id = %(a)s", {"a": clip})
    a.db.execute("INSERT INTO cost_entry (id, video_id, provider_id, amount_inr, estimated, note) VALUES (%(i)s, %(v)s, 'modal_l40s', 30, true, 't')",
                 {"i": uuid.uuid4(), "v": video})
    cost = a.c.get(f"/api/videos/{video}/cost").json()
    assert cost["acceptedSeconds"] == 3 and cost["acceptedFrom"] == "chosen clips"
    assert float(cost["costPerAcceptedSecondInr"]) == 10 and cost["rejectedTakes"] == 2 and cost["rejectedByKind"] == {"image": 1, "clip": 1}


# ---- the workflow: the stamp reaches the worker; the attempt is closed

def test_the_redo_workflow_passes_the_stamp_to_the_worker_and_closes_the_attempt():
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from studio.tests.test_video_workflow import FakeControl, ProducerActivitiesStub
    from studio.workflow import queues
    from studio.workflow import video_production as vp
    from studio.workflow.activities import activity_functions

    closed, media_inputs = [], []

    class Control(FakeControl):
        def shot_keyframe_request(self, video_id, shot_ids, owner_notes, policy, stamp=None):
            return {"videoId": video_id, "revision": stamp and stamp["revision"], "attemptId": stamp and stamp["attemptId"],
                    "jobs": [{"shotId": shot_ids[0], "provider": "modal_zimage", "prompt": "saved text"}]}

        def save_keyframes(self, video_id, request, result, keep_pod=False):
            return {"summary": "saved", "artifactJson": None}

        def finish_attempt(self, video_id, stamp, request, result, error):
            closed.append((stamp["attemptId"], None if result is None else result["results"][0]["provider"], error))

    @activity.defn(name="generate_keyframes")
    def generate(request):
        media_inputs.append(request)
        return {"results": [{"shotId": "s1", "uri": "s3://b/x.png", "provider": "modal_zimage"}], "modalGpuSeconds": 0}

    async def run():
        env = await WorkflowEnvironment.start_time_skipping()
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                async with Worker(env.client, task_queue=queues.CONTROL, workflows=vp.WORKFLOWS,
                                  activities=activity_functions(Control(), ProducerActivitiesStub()), activity_executor=pool), \
                        Worker(env.client, task_queue=queues.MEDIA, activities=[generate], activity_executor=pool):
                    stamp = {"attemptId": "att-1", "revision": 7, "kind": "shot", "quoteHash": "q"}
                    out = await env.client.execute_workflow(queues.SHOT_REDO_WORKFLOW, {"videoId": "v", "shotIds": ["s1"], "policy": "FREE",
                                                                                         "stamp": stamp}, id="stamped-redo", task_queue=queues.CONTROL)
                    assert out["summary"] == "saved"
                    old = await env.client.execute_workflow(queues.SHOT_REDO_WORKFLOW, {"videoId": "v", "shotIds": ["s1"], "policy": "FREE"},
                                                            id="old-caller-redo", task_queue=queues.CONTROL)
                    assert old["summary"] == "saved"
        finally:
            await env.shutdown()

    asyncio.run(run())
    assert media_inputs[0]["revision"] == 7 and media_inputs[0]["attemptId"] == "att-1", "the worker gets exactly the stamped revision"
    assert media_inputs[1]["revision"] is None, "an old caller's run takes the old path"
    assert closed == [("att-1", "modal_zimage", None)], "closed once, only for the stamped run"
