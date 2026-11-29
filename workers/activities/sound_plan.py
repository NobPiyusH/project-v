"""The AUDIO stage's sound plan turned into mix entries for the edit (workers/activities/mixing.py): one ambience bed per span, edge to edge so
there is no silent gap, and a one-shot cue on each shot with a visible event. Sounds come from the studio's CC0 library files named in the
plan; a bed without a library file asks Freesound (free key, CC0 / CC BY) for its query, and anything still missing becomes a quiet
procedural wind + rumble bed made by ffmpeg (no samples). Nothing here is paid."""

from __future__ import annotations

from pathlib import Path

from workers.activities import sfx
from workers.common import log, media_duration, run_ffmpeg

BED_VOLUME = 0.30  # under the music (0.12 of a louder track) and ducked under the voice like the old per-shot ambience (0.35)
CUE_VOLUME = 0.80  # a cue is heard: it marks the action
CUE_MAX_SEC = 4.0
PROCEDURAL_VOLUME = 0.9  # the generated bed is already quiet (pink wind -10 dB, brown rumble)


def procedural_bed(seconds: float, out: Path) -> Path:
    """Quiet wind + low rumble (tools/film4k/sound.py's bed without the drone or the hits), `seconds` long, 48 kHz stereo."""
    d = f"{max(0.5, seconds):.3f}"
    graph = (f"anoisesrc=d={d}:c=pink:a=0.5:r=48000,lowpass=f=900,highpass=f=120,tremolo=f=0.17:d=0.55,volume=0.30[w];"
             f"anoisesrc=d={d}:c=brown:a=0.9:r=48000,lowpass=f=95,volume=0.70[r];"
             "[w][r]amix=inputs=2:normalize=0,aformat=channel_layouts=stereo[out]")
    run_ffmpeg(["-filter_complex", graph, "-map", "[out]", "-ar", "48000", str(out)])
    return out


def entries(plan: dict, total: float, tmp: Path) -> tuple[list[dict], list[str]]:
    """-> (mix entries {path, startSec, durationSec, volume, loop, fadeIn?}, credit lines). total: the picture's real length (the last bed
    reaches it even when the edit held the last shot longer for the voice)."""
    out: list[dict] = []
    credits: list[str] = []
    beds = plan.get("beds") or []
    for i, b in enumerate(beds):
        start = float(b["startSec"])
        end = total if i == len(beds) - 1 else float(b["endSec"])
        dur = end - start
        if dur <= 0.05:
            continue
        path = Path(b["file"]) if b.get("file") else None
        credit = b.get("credit")
        if path is None or not path.is_file():
            path, credit = None, None
            if b.get("query"):
                got, fs_credits = sfx.fetch([{"query": b["query"], "startSec": start, "endSec": end}], tmp)
                if got:
                    path, credit = got[0]["path"], (fs_credits[0] if fs_credits else None)
        if path is None:
            out.append({"path": procedural_bed(dur, tmp / f"bed{i}.wav"), "startSec": start, "durationSec": dur, "volume": PROCEDURAL_VOLUME,
                        "loop": False})
            continue
        out.append({"path": path, "startSec": start, "durationSec": dur, "volume": BED_VOLUME, "loop": True})
        if credit and credit not in credits:
            credits.append(credit)
    for c in plan.get("cues") or []:
        path = Path(c["file"]) if c.get("file") else None
        at = float(c["atSec"])
        if path is None or not path.is_file() or at >= total:
            log.warning("Cue for shot %s skipped (sound file missing or past the end)", c.get("shot"))
            continue
        dur = min(CUE_MAX_SEC, media_duration(path), total - at)
        out.append({"path": path, "startSec": at, "durationSec": dur, "volume": CUE_VOLUME, "loop": False, "fadeIn": 0.01})
        if c.get("credit") and c["credit"] not in credits:
            credits.append(c["credit"])
    return out, credits
