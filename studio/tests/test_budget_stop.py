"""Video budget stop for rented GPUs (29 Nov 2026): a soft stop before a clip that would not fit, a hard stop only past a one-clip
cushion, so the clip in hand is never thrown away. No database: small fakes."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from studio.gpu import budget_stop as B
from studio.production.video_gpu import CAMERA_SECONDS_PER_81, motion_factor

VID, SHOT = uuid.uuid4(), uuid.uuid4()
FX = 94.0
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


class Budget:
    """Cap minus already-booked spend; refuses when the estimate does not fit."""

    def __init__(self, cap, spent):
        self.cap, self.spent, self.asked = Decimal(cap), Decimal(spent), []

    def video_refusal(self, video_id, estimate, what):
        self.asked.append(estimate)
        return None if self.spent + estimate <= self.cap else "over"


class Db:
    def __init__(self, lease_minutes=None, hourly=0.69, motion=None, budget=90):
        self.lease_minutes, self.hourly, self.motion, self.budget = lease_minutes, hourly, motion, budget

    def rows(self, sql, params=None):
        if "FROM gpu_pod_lease" in sql:
            if self.lease_minutes is None:
                return []
            return [{"created_at": NOW - timedelta(minutes=self.lease_minutes), "hourly_usd": self.hourly}]
        if "FROM shot" in sql:
            return [{"prompt_json": {"motion": self.motion} if self.motion else {}}]
        if "FROM video" in sql:
            return [{"budget_inr": self.budget}] if self.budget else []
        raise AssertionError(sql)


def test_next_clip_seconds_use_the_shots_sampler_settings():
    v1 = {"highSteps": 4, "lowSteps": 2, "highCfg": 3.5}
    assert B.next_clip_seconds(Db(motion=v1), SHOT) == CAMERA_SECONDS_PER_81 * motion_factor(v1)
    assert B.next_clip_seconds(Db(), SHOT) == CAMERA_SECONDS_PER_81


def test_soft_stop_when_the_next_clip_would_pass_the_budget():
    # 40 min on the pod so far (Rs 43) + a V1 clip (~14 min, Rs 15) = Rs 58 against Rs 50 left: stop before starting it
    v1 = {"highSteps": 4, "lowSteps": 2, "highCfg": 3.5}
    assert B.next_clip_fits(Db(lease_minutes=40, motion=v1), Budget(90, 40), FX, VID, SHOT, NOW) is not None
    # the same clip with the default graph (~6 min) still fits
    assert B.next_clip_fits(Db(lease_minutes=40), Budget(90, 40), FX, VID, SHOT, NOW) is None


def test_no_open_rental_never_stops_the_worker():
    assert B.next_clip_fits(Db(lease_minutes=None), Budget(1, 1), FX, VID, SHOT, NOW) is None


def test_hard_stop_waits_for_the_one_clip_cushion():
    budget = Budget(90, 40)  # Rs 50 left for the rental
    sec_at = {inr: inr / FX / 0.69 * 3600 for inr in (55, 75)}
    # Rs 55 projected: over the budget but inside the Rs 20 cushion -> keep running (the clip in hand finishes)
    assert not B.watchdog_must_stop(Db(), budget, FX, VID, 0.69, sec_at[55], 0)
    # Rs 75 projected: past the cushion -> terminate
    assert B.watchdog_must_stop(Db(), budget, FX, VID, 0.69, sec_at[75], 0)


def test_hard_stop_ignores_videos_without_a_budget():
    assert not B.watchdog_must_stop(Db(budget=0), Budget(0, 0), FX, VID, 0.69, 10 ** 6, 0)
