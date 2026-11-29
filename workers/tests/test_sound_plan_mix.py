"""The AUDIO stage's sound plan mixed by the edit: library beds loop to fill their span, a missing sound becomes the procedural bed, a cue plays
once, the voice sits on top, the result is about -14 LUFS with no silent gap. Tiny synthetic sounds made by ffmpeg; no network."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from workers.activities import mixing, sound_plan
from workers.common import ffmpeg_bin

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None and shutil.which(ffmpeg_bin()) is None, reason="needs ffmpeg")


def _ff(*args):
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def _tone(path, hz, sec, vol=0.3):
    _ff("-f", "lavfi", "-i", f"sine=frequency={hz}:duration={sec}:sample_rate=48000,volume={vol}", str(path))
    return path


def test_beds_cues_and_voice_mix_to_minus_14_lufs_without_a_silent_gap(tmp_path, monkeypatch):
    bed = _tone(tmp_path / "bed.wav", 220, 1.0)  # 1 s: must loop to fill 3 s
    cue = _tone(tmp_path / "cue.wav", 90, 0.4, 0.8)
    voice = _tone(tmp_path / "voice.wav", 700, 1.5, 0.5)
    monkeypatch.setattr(mixing, "download", lambda uri, dest: Path(shutil.copy(voice, dest)))
    plan = {"totalSec": 6.0,
            "beds": [{"query": "night", "startSec": 0.0, "endSec": 3.0, "source": "library", "file": str(bed), "credit": "bed CC0"},
                     {"query": None, "startSec": 3.0, "endSec": 6.0, "source": "procedural", "file": None, "credit": None}],
            "cues": [{"shot": 1, "atSec": 2.0, "file": str(cue), "credit": "cue CC0"},
                     {"shot": 2, "atSec": 9.0, "file": str(cue), "credit": "cue CC0"}]}
    fx, credits = sound_plan.entries(plan, 6.0, tmp_path)
    assert [e["loop"] for e in fx] == [True, False, False], "bed loops, the procedural bed and the one cue in range play once"
    assert fx[1]["startSec"] == 3.0 and fx[1]["durationSec"] == 3.0 and credits == ["bed CC0", "cue CC0"]
    out = mixing.mix_audio([{"uri": "s3://b/v.wav", "startSec": 1.0}], None, 6.0, tmp_path, tmp_path / "mix.wav",
                           lufs=-14.0, true_peak=-1.0, two_pass=True, sfx=fx)
    probe = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(out), "-af", "loudnorm=I=-14:TP=-1:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, check=True)
    measured = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", probe.stderr, re.S).group(0))
    assert float(measured["input_i"]) == pytest.approx(-14.0, abs=1.5)
    raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(out), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"], capture_output=True, check=True).stdout
    pcm = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    win = 2000  # 0.25 s
    rms = [float(np.sqrt(np.mean(pcm[i:i + win] ** 2))) for i in range(0, len(pcm) - win, win)]
    assert len(rms) >= 22 and min(rms) > 10 ** (-55 / 20), f"a silent gap in the mix: {min(rms):.6f}"


def test_a_procedural_bed_is_made_for_its_span(tmp_path):
    out = sound_plan.procedural_bed(2.0, tmp_path / "b.wav")
    from workers.common import media_duration

    assert media_duration(out) == pytest.approx(2.0, abs=0.05)
