"""Staged sampler for Fun Camera clips (29 Nov 2026 motion A/B): optional per-clip settings, default graph unchanged. No GPU, no network."""
from studio.media.types import ClipJob
from studio.production.video_gpu import motion_factor
from workers.pod import server as S

BASE = {"image": "aW1n", "camera": "slow_push", "prompt": "a woman stops and looks up", "seed": 7, "width": 720, "height": 1280, "frames": 81}


def test_no_motion_settings_is_the_proven_fast_graph():
    g = S.camera_graph(BASE, "in.png", "clip/x", {})
    assert g["13"]["inputs"]["cfg"] == 1.0 and g["13"]["inputs"]["steps"] == S.STEPS
    assert g["3"]["inputs"]["strength_model"] == 1.0 and g["5"]["inputs"]["shift"] == S.SHIFT


def test_staged_settings_reach_the_high_noise_pass_only():
    m = {"highSteps": 4, "lowSteps": 2, "highCfg": 3.5, "highLora": 0.6, "shift": 5.0}
    g = S.camera_graph({**BASE, "motion": m}, "in.png", "clip/x", {})
    hi, lo = g["13"]["inputs"], g["14"]["inputs"]
    assert (hi["cfg"], hi["steps"], hi["end_at_step"]) == (3.5, 6, 4)
    assert (lo["cfg"], lo["steps"], lo["start_at_step"]) == (1.0, 6, 4)
    assert g["3"]["inputs"]["strength_model"] == 0.6 and g["4"]["inputs"]["strength_model"] == 1.0
    assert g["5"]["inputs"]["shift"] == 5.0 == g["6"]["inputs"]["shift"]


def test_high_lora_zero_drops_the_speed_lora_on_the_high_expert():
    g = S.camera_graph({**BASE, "motion": {"highLora": 0.0, "highSteps": 6, "highCfg": 3.0}}, "in.png", "clip/x", {})
    assert "3" not in g and g["5"]["inputs"]["model"] == ["1", 0]


def test_bad_motion_settings_are_refused():
    assert S.validate_clip({**BASE, "motion": {"highCfg": 9}})
    assert S.validate_clip({**BASE, "motion": {"highSteps": 2.5}})
    assert S.validate_clip({**BASE, "motion": {"turbo": 1}})
    assert not S.validate_clip({**BASE, "motion": {"highSteps": 4, "highCfg": 3.0}})


def test_gpu_time_estimate_grows_with_guided_steps():
    assert motion_factor(None) == 1.0
    assert motion_factor({"highSteps": 4, "lowSteps": 2, "highCfg": 3.5}) == 2.5
    job = ClipJob("s", 1, 1, "draft", "camera", "s3://x", "p", 720, 1280, 81, 1, camera="slow_push", motion={"highSteps": 4})
    assert job.motion == {"highSteps": 4}


def test_action_shots_get_v1_by_default_and_calm_shots_stay_fast():
    from studio.production.video_gpu import ACTION_MOTION, shot_motion
    event = {"subject": "a dog", "action": "runs", "startState": "left", "endState": "right"}
    assert shot_motion({"visibleEvent": event}) == ACTION_MOTION
    assert shot_motion({}) is None  # calm shot: the fast default
    assert shot_motion({"visibleEvent": event, "motion": {}}) is None  # the plan chose fast on purpose
    assert shot_motion({"motion": {"highSteps": 6}}) == {"highSteps": 6}  # the plan's own settings win
