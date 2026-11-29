"""Lay an exact sky plate (the Blender ring render) over an AI clip's sky, following the clip's own camera move.

Why (29 Nov 2026): Wan keeps the street and the person but repaints the ring every frame, so the ring smears and its gaps fade. Here the AI
clip keeps everything below the skyline and the sky comes from the Blender plate, moved with the same push-in as the buildings.

How:
1. Align the plate to the clip's first frame (the keyframe was painted from this plate, so its sky nearly matches): best scale + shift.
2. Sky mask on frame 0: columns are sky from the top down to the first solid object (roof, pole); thin wires stay from the clip.
3. Camera move per frame: the scale + shift that best maps frame 0's buildings onto frame n (searched, coarse to fine, on a small copy).
4. Each frame: the plate and the mask are moved by that transform; the plate replaces the sky with a soft 2 px edge, plus film grain.

Run: uv run --group studio python tools/blender/earth_rings/sky_replace.py <clip.mp4> <plate.png> <out.mp4>
The studio's SKY_LAYER step (studio/production/sky_stage.py, media worker workers/activities/sky_layer.py) calls main() for each shot whose
plan beat names a `skyPlate`.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

Q = 4  # search on a 1/4-size copy


def warp(img: Image.Image, s: float, tx: float, ty: float, resample=Image.BILINEAR) -> Image.Image:
    """Scale s about the image centre, then shift (tx, ty) pixels. PIL wants the inverse map (output -> source)."""
    w, h = img.size
    cx, cy = w / 2, h / 2
    a = 1 / s
    return img.transform(img.size, Image.AFFINE, (a, 0, cx - (cx + tx) * a, 0, a, cy - (cy + ty) * a), resample=resample)


def gray(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("L"), dtype=np.float32)


def search(src: Image.Image, dst: np.ndarray, weight: np.ndarray, start=(1.0, 0.0, 0.0), spans=((0.08, 12), (0.02, 3), (0.004, 0.75)),
           steps=9) -> tuple[float, float, float]:
    """Best (s, tx, ty) so that warp(src) matches dst where weight > 0 (mean absolute difference), coarse to fine around `start`."""
    best = start
    for ds, dt in spans:
        s0, x0, y0 = best
        err_best = None
        for s in np.linspace(s0 - ds, s0 + ds, steps):
            for tx in np.linspace(x0 - dt, x0 + dt, steps):
                for ty in np.linspace(y0 - dt, y0 + dt, steps):
                    g = gray(warp(src, float(s), float(tx), float(ty)))
                    e = float((np.abs(g - dst) * weight).sum() / max(weight.sum(), 1))
                    if err_best is None or e < err_best:
                        err_best, best = e, (float(s), float(tx), float(ty))
    return best


def sky_mask(frame0: np.ndarray, plate0: np.ndarray) -> np.ndarray:
    """1 = sky. A pixel is sky-like when it is close to the aligned plate; a column is sky from the top down to its first run of >= 6
    non-sky pixels (a roof or a pole). Thin wires (short runs) are kept from the clip."""
    diff = np.abs(frame0 - plate0).mean(axis=2)
    like = diff < 38
    h, w = like.shape
    depth = np.full(w, h, np.int32)
    for x in range(w):
        run = 0
        for y in range(h):
            if like[y, x]:
                run = 0
                continue
            run += 1
            if run >= 6:
                depth[x] = y - 5
                break
    # A column that reaches much deeper than its neighbours is a gap between buildings or a street light, not sky: the edge follows the
    # shallowest column within 15 px each side (first try, 29 Nov 2026, left bright pillars at the skyline).
    depth = np.array([depth[max(0, x - 15): x + 16].min() for x in range(w)])
    ys = np.arange(h)[:, None]
    col = ys < depth[None, :]
    # Near the horizon the clip keeps its own dusk glow: full plate above 52% of the height, fading out by 64%.
    fade = np.clip((0.64 * h - ys) / (0.12 * h), 0, 1)
    return (col & (diff < 70)) * fade.astype(np.float32)


def main(clip: str, plate_path: str, out: str, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", heartbeat=None) -> None:
    """heartbeat: called once per frame (the media worker's activity heartbeat); None from the command line."""
    tmp = Path(tempfile.mkdtemp(prefix="skyrep_"))
    try:
        subprocess.run([ffmpeg, "-v", "error", "-i", clip, str(tmp / "f%04d.png")], check=True)
        fps = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", clip],
                             capture_output=True, text=True, check=True).stdout.strip()
        frames = sorted(tmp.glob("f*.png"))
        f0 = Image.open(frames[0]).convert("RGB")
        W, H = f0.size
        plate = Image.open(plate_path).convert("RGB").resize((W, H), Image.LANCZOS)

        # 1. plate -> frame 0, on the top 40% (sky and ring only)
        small = (W // Q, H // Q)
        top = np.zeros((small[1], small[0]), np.float32)
        top[: int(small[1] * 0.40)] = 1
        s, tx, ty = search(plate.resize(small, Image.BILINEAR), gray(f0.resize(small, Image.BILINEAR)), top)
        plate0 = warp(plate, s, tx * Q, ty * Q, Image.BICUBIC)
        print(f"plate aligned: scale {s:.3f}, shift {tx * Q:.1f}, {ty * Q:.1f} px", flush=True)

        # 2. sky mask
        mask0 = sky_mask(np.asarray(f0, np.float32), np.asarray(plate0, np.float32))
        print(f"sky = {mask0.mean() * 100:.0f}% of the frame", flush=True)
        m_img = Image.fromarray((mask0 * 255).astype(np.uint8))

        # 3. buildings used for tracking: not sky, above the street, not the person (lower middle)
        track = (1 - mask0)
        track[int(H * 0.72):] = 0
        track[: int(H * 0.25)] = 0
        t_small = np.asarray(Image.fromarray((track * 255).astype(np.uint8)).resize(small, Image.NEAREST), np.float32) / 255
        f0_small = f0.resize(small, Image.BILINEAR)

        outdir = tmp / "out"
        outdir.mkdir()
        params = (1.0, 0.0, 0.0)
        rng = np.random.default_rng(7)
        for i, fp in enumerate(frames):
            if heartbeat is not None:
                heartbeat(i)
            fr = Image.open(fp).convert("RGB")
            if i > 0:
                params = search(f0_small, gray(fr.resize(small, Image.BILINEAR)), t_small, start=params,
                                spans=((0.02, 3), (0.004, 0.75), (0.001, 0.2)), steps=7)
            s, tx, ty = params
            p = np.asarray(warp(plate0, s, tx * Q, ty * Q, Image.BICUBIC), np.float32)
            m = warp(m_img, s, tx * Q, ty * Q, Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))
            m = np.asarray(m, np.float32)[..., None] / 255
            p = p + rng.normal(0, 2.2, p.shape)  # film grain so the plate sits in the video
            o = p * m + np.asarray(fr, np.float32) * (1 - m)
            Image.fromarray(np.clip(o, 0, 255).astype(np.uint8)).save(outdir / fp.name)
            if i % 10 == 0:
                print(f"frame {i}: scale {s:.3f}, shift {tx * Q:.1f}, {ty * Q:.1f}", flush=True)
        subprocess.run([ffmpeg, "-v", "error", "-y", "-framerate", fps, "-i", str(outdir / "f%04d.png"), "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", "-crf", "16", out], check=True)
        print("DONE", out, flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
