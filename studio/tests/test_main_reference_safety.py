"""Protect selected-reference requests and distinguish terminal failures from storage failures."""
import asyncio
from types import SimpleNamespace

import pytest
from temporalio.exceptions import ApplicationError

from studio.workflow import video_production as vp
from studio.workflow.activities import ControlActivities


@pytest.mark.parametrize("selected,marker", [(True, True), (False, True), (True, False)])
def test_main_keyframes_reference_request_uses_one_attempt(monkeypatch, selected, marker):
    captured = []
    async def execute(name, req, **opts):
        captured.append((name, req, opts))
        return {"results": []}
    monkeypatch.setattr(vp.workflow, "patched", lambda _: marker)
    monkeypatch.setattr(vp.workflow, "execute_activity", execute)
    request = {"jobs": [{"referenceAssets": [{"assetId": "x"}] if selected else None}]}
    asyncio.run(vp._media("generate_keyframes", request))
    _, sent, opts = captured[0]
    expected = selected and marker
    assert bool(sent.get("singleAttempt")) is expected
    assert opts["retry_policy"].maximum_attempts == (1 if expected else 3)
    assert "singleAttempt" not in request


def test_reference_policy_does_not_change_other_media(monkeypatch):
    async def execute(name, req, **opts):
        return opts["retry_policy"].maximum_attempts
    monkeypatch.setattr(vp.workflow, "patched", lambda _: True)
    monkeypatch.setattr(vp.workflow, "execute_activity", execute)
    assert asyncio.run(vp._media("generate_music", {"jobs": [{"referenceAssets": [{}]}]})) == 3


@pytest.mark.parametrize("message,terminal", [
    ("No keyframes were produced: 403 billing refused", True),
    ("Database temporarily unavailable", False),
])
def test_terminal_provider_failure_not_retried_but_storage_failure_can_retry(message, terminal):
    def fail(*args):
        raise RuntimeError(message)
    shots = SimpleNamespace(save_keyframes=fail)
    control = object.__new__(ControlActivities)
    control.shots = shots
    request = {"videoId": "00000000-0000-0000-0000-000000000001", "geminiImageModel": "test",
               "modalApp": "none", "modalClass": "none", "jobs": []}
    result = {"results": [], "modalGpuSeconds": 0}
    with pytest.raises(ApplicationError if terminal else RuntimeError) as raised:
        control.save_keyframes(request["videoId"], request, result)
    if terminal:
        assert raised.value.non_retryable and raised.value.type == "NoKeyframesProduced"
