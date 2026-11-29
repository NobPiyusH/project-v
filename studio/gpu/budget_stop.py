"""When a video's rented GPU must stop because of the video's budget (29 Nov 2026).

Two levels, so a clip in progress is not thrown away:
- soft stop (`next_clip_fits`): before each new clip the media worker asks the studio; if the pod time so far plus that clip's estimate
  would pass the video's budget, no new clip starts. Finished clips are already saved, so a soft stop loses nothing.
- hard stop (`watchdog_must_stop`): the watchdog terminates the pod only when the projected rental passes the budget by more than
  OVERRUN_INR. The cushion lets the clip in hand finish; it is about one staged-sampler clip on an A6000 (13 min at $0.69/h ~ Rs 14).

Before this, the watchdog stopped the pod the moment the projection passed the budget and the clip in progress was lost (motion A/B,
29 Nov 2026: about Rs 12-15 of a half-rendered clip).
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

OVERRUN_INR = Decimal(20)


def _projected_inr(hourly_usd: float, seconds: float, fx: float) -> Decimal:
    return Decimal(str(hourly_usd * seconds / 3600 * fx))


def watchdog_must_stop(db: Any, budget: Any, fx: float, video_id: uuid.UUID, hourly_usd: float, live_seconds: float,
                       shutdown_seconds: float) -> bool:
    """True when the rental, projected to the moment the pod would be gone, passes the video's budget by more than OVERRUN_INR."""
    rows = db.rows("SELECT budget_inr FROM video WHERE id = %(id)s AND budget_inr > 0", {"id": video_id})
    if not rows:
        return False
    projected = _projected_inr(hourly_usd, live_seconds + shutdown_seconds, fx) - OVERRUN_INR
    return budget.video_refusal(video_id, max(projected, Decimal("0.01")), "this GPU rental") is not None


def next_clip_seconds(db: Any, shot_id: uuid.UUID | None) -> float:
    """Pod seconds of the next clip: the measured camera-clip time times the shot's staged-sampler factor."""
    from studio.production.video_gpu import CAMERA_SECONDS_PER_81, motion_factor, shot_motion

    if shot_id is None:
        return CAMERA_SECONDS_PER_81
    rows = db.rows("SELECT prompt_json FROM shot WHERE id = %(s)s", {"s": shot_id})
    if not rows:
        return CAMERA_SECONDS_PER_81
    p = rows[0]["prompt_json"]
    p = p if isinstance(p, dict) else json.loads(p or "{}")
    return CAMERA_SECONDS_PER_81 * motion_factor(shot_motion(p))


def next_clip_fits(db: Any, budget: Any, fx: float, video_id: uuid.UUID, next_shot: uuid.UUID | None,
                   now: datetime | None = None) -> str | None:
    """None when one more clip fits the video's budget, else the reason (the worker then starts no new clip)."""
    rows = db.rows("SELECT created_at, hourly_usd FROM gpu_pod_lease WHERE dream_short_id = %(v)s AND released_at IS NULL "
                   "ORDER BY created_at DESC LIMIT 1", {"v": video_id})
    if not rows or not rows[0]["hourly_usd"]:
        return None  # no open rental for this video (or price unknown): nothing to judge here; the watchdog still guards it
    now = now or datetime.now(UTC)
    live = max(0.0, (now - rows[0]["created_at"]).total_seconds())
    projected = _projected_inr(float(rows[0]["hourly_usd"]), live + next_clip_seconds(db, next_shot), fx)
    return budget.video_refusal(video_id, max(projected, Decimal("0.01")), "the next clip on the GPU")
