"""sky_layer_composite on a tiny synthetic clip made by ffmpeg lavfi in a temp dir: no network, no pods, no paid calls (storage is faked)."""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("temporalio")

from temporalio.exceptions import ApplicationError  # noqa: E402

from workers.activities import sky_layer as m  # noqa: E402
from workers.common import ffmpeg_bin  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None and shutil.which(ffmpeg_bin()) is None, reason="needs ffmpeg")


def _ff(*args):
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture
def world(tmp_path, monkeypatch):
    # A blue sky over a grey "building" block with dark windows; the plate is the same sky with the exact (white) ring painted in it.
    W, H = 96, 160
    frame = np.zeros((H, W, 3), np.uint8)
    frame[:] = (90, 140, 220)
    frame[int(H * 0.45):] = (110, 110, 110)
    frame[int(H * 0.5):int(H * 0.7):6, ::8] = (30, 30, 30)
    frame[20:30, 30:66] = (238, 222, 222)  # the AI clip's softer copy of the ring: the plate is aligned on it
    plate = frame.copy()
    plate[int(H * 0.45):] = (90, 140, 220)
    plate[20:30, 30:66] = (252, 252, 252)
    Image.fromarray(frame).save(tmp_path / "f.png")
    clip = tmp_path / "clip.mp4"
    _ff("-loop", "1", "-i", str(tmp_path / "f.png"), "-t", "0.5", "-r", "8", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip))
    Image.fromarray(plate).save(tmp_path / "plate.png")
    puts = {}
    monkeypatch.setattr(m, "download", lambda uri, dest: Path(shutil.copy(clip, dest)))
    monkeypatch.setattr(m, "put_file", lambda key, path, ct: puts.setdefault(key, Path(shutil.copy(path, tmp_path / "uploaded.mp4"))) and f"s3://b/{key}")
    return tmp_path, puts


def _req(plate):
    return {"videoId": "v1", "kind": "draft", "jobs": [{"shotId": "s1", "shotNumber": 1, "clipAssetId": "a1", "clipUri": "s3://b/c.mp4",
                                                        "platePath": str(plate), "kind": "draft"}]}


def test_the_plate_replaces_the_sky_and_the_building_stays(world):
    tmp, puts = world
    r = m.sky_layer_composite(_req(tmp / "plate.png"))
    res = r["results"][0]
    assert res["videoUri"] == "s3://b/videos/v1/clips/s1-draft-sky.mp4" and list(puts) == ["videos/v1/clips/s1-draft-sky.mp4"]
    assert (res["width"], res["height"]) == (96, 160) and res["clipAssetId"] == "a1" and len(res["plateSha256"]) == 64
    _ff("-i", str(tmp / "uploaded.mp4"), "-frames:v", "1", str(tmp / "out0.png"))
    out = np.asarray(Image.open(tmp / "out0.png").convert("RGB"), np.int32)
    ring = out[22:28, 36:60].mean(axis=(0, 1))
    assert ring[1] > 240 and ring[2] > 240, f"the plate's exact ring replaces the clip's softer one, got {ring}"
    building = out[int(160 * 0.8):, :].mean(axis=(0, 1))
    assert abs(building - 110).max() < 25, f"the building is kept from the clip, got {building}"


def test_a_missing_plate_is_not_retried(world):
    tmp, _ = world
    with pytest.raises(ApplicationError) as e:
        m.sky_layer_composite(_req(tmp / "nope.png"))
    assert e.value.non_retryable and e.value.type == m.INPUT_MISSING
