"""Keyframes: one still per shot. The control plane decides the provider per shot (hero -> Nano Banana via the paid
Gemini API, the rest -> Z-Image Turbo on free Modal credits); this activity just executes those decisions."""

from __future__ import annotations

import concurrent.futures
import hashlib
import io
import time
import urllib.request

import modal
from google.genai import types
from PIL import Image
from temporalio import activity

from workers.common import BUCKET, MEDIA_TIMEOUT_MS, exists, gemini, get_bytes, log, put_bytes, usage_dict, with_models

POD_MODEL_NAMES = {"zimage": "Tongyi-MAI/Z-Image-Turbo", "flux2-klein": "FLUX.2 klein 4B"}  # licence: Apache-2.0
MODAL_BATCH = 8 # images per Modal call; heartbeat between batches
POD_PROVIDER = "gpu_pod"  # same value as DreamService.POD (Java); the job provider for pictures made on the rented GPU pod


def _references(query: str) -> tuple[list, list[str]]:
    """Up to 2 licence-safe real photos of the subject (Wikimedia Commons) as image parts, plus their credit lines.
    A failed lookup just means no references: the keyframe is still made."""
    if not query:
        return [], []
    from workers.activities.footage import reference_photos

    parts, credits = [], []
    try:
        for r in reference_photos(query, 2):
            req = urllib.request.Request(r["thumbUrl"], headers={"User-Agent": "projectv-studio/1.0 (private documentary tool)"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                parts.append(types.Part.from_bytes(data=resp.read(), mime_type="image/jpeg"))
            credits.append(f"{r['title']} ({r['author'] or 'Wikimedia Commons'}, {r['licence']})")
    except Exception as e:  # noqa: BLE001
        log.warning("Reference photos for %r unavailable (%s)", query, type(e).__name__)
    return parts, credits


def _nano_banana(req: dict, job: dict) -> dict:
    t = time.time()
    selected = job.get("referenceAssets") or []
    refs, credits = [], []
    if selected:
        if len(selected) > 4:
            raise RuntimeError("At most four selected references are supported")
        for reference in selected:
            data = get_bytes(reference["uri"])
            if len(data) > 20 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != reference["sha256"]:
                raise RuntimeError("Selected reference bytes do not match the approved content hash or exceed 20 MB")
            with Image.open(io.BytesIO(data)) as image:
                mime = Image.MIME.get(image.format)
                image.verify()
            if mime != reference["mimeType"] or mime not in ("image/png", "image/jpeg", "image/webp"):
                raise RuntimeError("Selected reference image type does not match its recorded MIME type")
            refs.append(types.Part.from_bytes(data=data, mime_type=mime))
            credits.append(f"selected asset {reference['assetId']} sha256 {reference['sha256']}")
    else:
        refs, credits = _references(job.get("referenceQuery") or "")
    # Real photos teach the model what the subject really looks like; the composition stays the prompt's own.
    contents = ([*refs, f"The image(s) above are approved visual references of {job.get('referenceQuery') or 'the subject'}. Use them ONLY for "
                 "the subject's true anatomy, shape and colours; do not copy their composition, background or "
                 "lighting.\n\n" + job["prompt"]] if refs else job["prompt"])
    def generate(m):
        return gemini().models.generate_content(
        model=m,
        contents=contents,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=job.get("aspectRatio", "16:9"), image_size=job.get("imageSize", "1K")),
            http_options=types.HttpOptions(timeout=MEDIA_TIMEOUT_MS),
        ),
    )
    if req.get("singleAttempt"):
        models = [m.strip() for m in req["geminiImageModel"].split(",") if m.strip()]
        if not models:
            raise ValueError("No image model configured")
        used = models[0]
        from workers import gemini_pool
        response = gemini_pool.execute(lambda: generate(used), f"image {job['shotId']}", single_attempt=True)
    else:
        used, response = with_models(req["geminiImageModel"], generate, what=f"image {job['shotId']}")
    for part in response.candidates[0].content.parts:
        if part.inline_data and (part.inline_data.mime_type or "").startswith("image"):
            mime = part.inline_data.mime_type
            ext = "png" if "png" in mime else "jpg"
            uri = put_bytes(f"videos/{req['videoId']}/keyframes/{job['shotId']}-{job['attempt']}.{ext}",
                            part.inline_data.data, mime)
            return {"shotId": job["shotId"], "uri": uri, "provider": "gemini_api", "model": used,
                    "seed": None, "seconds": round(time.time() - t, 2), "usage": usage_dict(response), "error": None,
                    "references": credits}
    raise RuntimeError("Image model returned no image")


def _safe(fn, req, job):
    try:
        return fn(req, job)
    except Exception as e:  # one bad shot must not lose the whole batch
        log.warning("keyframe_failed video=%s shot=%s provider=%s error_type=%s", req.get("videoId"), job.get("shotId"),
                    job.get("provider"), type(e).__name__)
        return {"shotId": job["shotId"], "uri": None, "provider": job["provider"], "error": f"{type(e).__name__}: {e}"[:500]}


@activity.defn(name="generate_keyframes")
def generate_keyframes(req: dict) -> dict:
    """req: {videoId, geminiImageModel, modalApp, modalClass,
             jobs:[{shotId, attempt, provider: gemini_api|modal_zimage, prompt, width, height, aspectRatio, imageSize, seed}]}
    -> {results:[{shotId, uri, provider, model, seed, seconds, usage, error}], modalGpuSeconds}"""
    jobs = req["jobs"]
    log.info("keyframe_batch_started video=%s count=%d single_attempt=%s", req.get("videoId"), len(jobs), bool(req.get("singleAttempt")))
    results: list[dict] = []

    gem_jobs = [j for j in jobs if j["provider"] == "gemini_api"]
    modal_jobs = [j for j in jobs if j["provider"] == "modal_zimage"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        gem_futures = [pool.submit(_safe, _nano_banana, req, j) for j in gem_jobs]

        modal_seconds = 0.0
        if modal_jobs:
            zimage = modal.Cls.from_name(req.get("modalApp", "projectv-zimage"), req.get("modalClass", "ZImage"))()
            for i in range(0, len(modal_jobs), MODAL_BATCH):
                batch = modal_jobs[i:i + MODAL_BATCH]
                payload = [{"id": j["shotId"], "prompt": j["prompt"], "width": j.get("width", 1344),
                            "height": j.get("height", 768), "seed": j.get("seed", 0)} for j in batch]
                try:
                    out = zimage.generate.remote(payload)
                except Exception as e:
                    results += [{"shotId": j["shotId"], "uri": None, "provider": "modal_zimage",
                                 "error": f"{type(e).__name__}: {e}"[:500]} for j in batch]
                    continue
                by_id = {j["shotId"]: j for j in batch}
                for r in out:
                    j = by_id[r["id"]]
                    uri = put_bytes(f"videos/{req['videoId']}/keyframes/{j['shotId']}-{j['attempt']}.png", r["png"], "image/png")
                    modal_seconds += r["seconds"]
                    results.append({"shotId": j["shotId"], "uri": uri, "provider": "modal_zimage",
                                    "model": "Tongyi-MAI/Z-Image-Turbo", "seed": r["seed"],
                                    "seconds": round(r["seconds"], 2), "usage": {}, "error": None})
                activity.heartbeat(len(results))

        pod_seconds = _pod_pictures(req, [j for j in jobs if j["provider"] == POD_PROVIDER], results)

        for f in concurrent.futures.as_completed(gem_futures):
            results.append(f.result())
            activity.heartbeat(len(results))

    log.info("keyframe_batch_finished video=%s completed=%d failed=%d", req.get("videoId"),
             sum(bool(r.get("uri")) for r in results), sum(not r.get("uri") for r in results))
    return {"results": results, "modalGpuSeconds": round(modal_seconds, 2), "podGpuSeconds": round(pod_seconds, 2)}


def _pod_pictures(req: dict, jobs: list[dict], results: list[dict]) -> float:
    """Z-Image pictures on the Short's rented GPU pod (gpuUrl). Each picture is its own job, so a lost
    instance only costs that picture a resubmit. Returns the GPU seconds the worker reported."""
    if not jobs:
        return 0.0
    from workers.pod import client as podc

    url = (req.get("gpuUrl") or "").rstrip("/")
    seconds = 0.0
    pod = podc.Rented(req.get("progressUrl") or "http://127.0.0.1:8080", req["videoId"], url,
                      float(req.get("readyTimeoutSeconds") or 1800), activity_beat)  # a vanished pod is replaced once
    # Pictures of one model run back to back: the pod keeps a model loaded and never swaps per picture.
    for j in sorted(jobs, key=lambda x: x.get("podModel") or "zimage"):
        model = j.get("podModel") or "zimage"  # "zimage" (default) or "flux2-klein"
        # Z-Image keeps its old file name; another model gets its own, so two models never reuse each other's picture.
        key = f"videos/{req['videoId']}/keyframes/{j['shotId']}-{j['attempt']}" + ("" if model == "zimage" else f"-{model}") + ".png"
        if exists(key):
            # A Retry after a failed step: this take was already rendered and saved (same shot, attempt, seed and
            # prompt), only the step's save was lost. Reuse it instead of paying the GPU for it again.
            results.append({"shotId": j["shotId"], "uri": f"s3://{BUCKET}/{key}", "provider": POD_PROVIDER,
                            "model": POD_MODEL_NAMES.get(model, model), "seed": int(j.get("seed") or 0), "seconds": 0.0,
                            "usage": {}, "error": None, "reused": True})
            activity_beat(len(results))
            continue
        try:
            if not url:
                raise RuntimeError("GPU pod route: the control plane sent no container group URL")
            payload = {"prompt": j["prompt"], "seed": int(j.get("seed") or 0),
                       "width": int(j.get("width", 768)), "height": int(j.get("height", 1344))}
            if model != "zimage":
                payload["model"] = model
            png, info = pod.run("picture", payload)
            uri = put_bytes(key, png, "image/png")
            s = float(info.get("seconds") or 0)
            seconds += s
            results.append({"shotId": j["shotId"], "uri": uri, "provider": POD_PROVIDER,
                            "model": POD_MODEL_NAMES.get(model, model),
                            "seed": int(j.get("seed") or 0), "seconds": round(s, 2), "usage": {}, "error": None})
        except Exception as e:  # noqa: BLE001 - one bad shot must not lose the batch
            results.append({"shotId": j["shotId"], "uri": None, "provider": POD_PROVIDER, "error": f"{type(e).__name__}: {e}"[:500]})
        activity_beat(len(results))
    return seconds


def activity_beat(detail) -> None:
    from workers.common import beat

    beat(detail)
