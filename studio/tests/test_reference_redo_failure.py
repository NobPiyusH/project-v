import asyncio

import pytest

from studio.workflow import video_production as vp


@pytest.mark.parametrize("outputs,expected,save", [
    ([{"shotId": "s1", "uri": None, "error": "403 billing refused"}], "billing refused", False),
    ([{"shotId": "s1", "uri": "s3://b/image.png", "error": None}], "saved", True),
    ([], "saved", True),
])
def test_redo_reports_failure_without_repeating_generation(monkeypatch, outputs, expected, save):
    calls = []
    async def ctl(name, *args, **kwargs):
        calls.append((name, args))
        if name == "shot_keyframe_request":
            return {"jobs": [{"shotId": "s1", "referenceAssets": [{"assetId": "a"}]}]}
        if name == "save_keyframes":
            return {"summary": "saved"}
    async def media(name, request, options):
        calls.append((name, (request, options)))
        return {"results": outputs}
    monkeypatch.setattr(vp, "_ctl", ctl)
    monkeypatch.setattr(vp, "_media", media)
    monkeypatch.setattr(vp.workflow, "patched", lambda marker: True)
    result = asyncio.run(vp.ShotRedoWorkflow().run({"videoId": "v", "shotIds": ["s1"]}))
    assert expected in result["summary"]
    assert len([c for c in calls if c[0] == "generate_keyframes"]) == 1
    assert any(c[0] == "save_keyframes" for c in calls) is save
    if not save:
        assert any(c[0] == "mark_shots" and c[1][2] == "FAILED" and "billing refused" in c[1][3] for c in calls)
    media_call = next(c for c in calls if c[0] == "generate_keyframes")
    assert media_call[1][1]["retry_policy"].maximum_attempts == 1
