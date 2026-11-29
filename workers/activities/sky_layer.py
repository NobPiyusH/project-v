"""Sky / object layer (SKY_LAYER step of DRAFT_GEN and FINAL_GEN): a plan beat's `skyPlate` (a LOCAL picture, nothing downloaded or generated) laid
over that shot's clip, following the clip's own camera move (tools/blender/earth_rings/sky_replace.py). Free: CPU work on the laptop.

Why (29 Nov 2026): Wan repaints the sky every frame, so an exact object in it (the Blender ring) smears. The clip keeps everything below the
skyline; the sky comes from the plate. A plate that is missing is a non-retryable error (retrying cannot fix it).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

from tools.blender.earth_rings import sky_replace
from workers.activities.moon_layer import probe
from workers.common import download, ffmpeg_bin, ffprobe_bin, log, media_duration, put_file, workdir

INPUT_MISSING = "SkyLayerInputMissing"


def _beat(i: int) -> None:
    try:
        activity.heartbeat(i)
    except RuntimeError:  # not inside an activity (tests, command line)
        pass


def composite_one(job: dict, video_id: str, tmp: Path) -> dict:
    """One shot: download its clip, lay the plate over its sky, upload the result. -> the job's result row."""
    plate = Path(job["platePath"])
    if not plate.is_file():
        raise ApplicationError(f"The sky plate of shot #{job.get('shotNumber')} was not found: {job['platePath']!r} (set skyPlate in the plan "
                               r"to a local PNG under E:\project-data or the repo).", type=INPUT_MISSING, non_retryable=True)
    src = download(job["clipUri"], tmp / f"{job['shotId']}-in.mp4")
    out = tmp / f"{job['shotId']}-sky.mp4"
    sky_replace.main(str(src), str(plate), str(out), ffmpeg=ffmpeg_bin(), ffprobe=ffprobe_bin(), heartbeat=_beat)
    info = probe(out)
    uri = put_file(f"videos/{video_id}/clips/{job['shotId']}-{job['kind']}-sky.mp4", out, "video/mp4")
    return {"shotId": job["shotId"], "clipAssetId": job["clipAssetId"], "videoUri": uri, "width": info["width"], "height": info["height"],
            "fps": info["fps"], "durationSec": round(media_duration(out), 3), "plateSha256": hashlib.sha256(plate.read_bytes()).hexdigest()}


@activity.defn(name="sky_layer_composite")
def sky_layer_composite(req: dict) -> dict:
    """req: {videoId, kind, jobs[{shotId, shotNumber, clipAssetId, clipUri, platePath, kind}]} -> {results[...]}"""
    results = []
    with workdir("sky") as tmp:
        for job in req.get("jobs") or []:
            results.append(composite_one(job, req["videoId"], Path(tmp)))
            log.info("Sky layer for %s shot #%s: %s", req["videoId"], job.get("shotNumber"), results[-1]["videoUri"])
    return {"results": results}
