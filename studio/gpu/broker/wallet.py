"""Budget wallet for rented GPUs, kept in our own cost ledger: spent = this month's cost_entry rows of the provider. A provider
with no cap in config (or 0) is blocked. Amounts are USD; the ledger stores INR, converted by fx. Port of GpuWallet."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

from studio.agents.jfmt import fixed
from studio.db import Db
from studio.gpu.broker.config import BrokerConfig
from studio.ledger import BudgetGuard, Pricing

VIDEO_CAP = "Video cap"  # a per-video refusal starts with this text (BudgetGuard.video_refusal)
DAILY_CAP = "Today's GPU limit"  # a daily-cap refusal starts with this text (the broker turns it into the Short's message)
NAMES = {"runpod": "RunPod", "vast": "Vast.ai", "jarvislabs": "JarvisLabs", "e2e": "E2E Networks", "cloudrift": "CloudRift",
         "shadeform": "Shadeform", "modal": "Modal"}


def _month_reset(now: datetime) -> str:
    """'1 Dec': the day this month's limits start again (UTC calendar month, as the ledger counts them)."""
    nxt = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=UTC)
    return f"{nxt.day} {nxt.strftime('%b')}"


def _limit_words(what: str, cap: float, spent: float, need: float, resets: str) -> str:
    """Plain words for a limit the owner set (observation C, 29 Nov 2026)."""
    if cap - spent < 0.01:
        return f"{what} (${fixed(cap, 2)}, set by you) is used up: ${fixed(spent, 2)} spent; resets {resets}."
    return (f"{what} (${fixed(cap, 2)}, set by you) is nearly used up: ${fixed(spent, 2)} spent, ${fixed(cap - spent, 2)} left, and this "
            f"step needs about ${fixed(need, 2)}; resets {resets}.")


class GpuWallet:
    def __init__(self, config: BrokerConfig, spent_usd_this_month: Callable[[str], float],
                 spent_usd_today: Callable[[], float] = lambda: 0.0,
                 video_refusal: Callable[[uuid.UUID, float, float, bool], str | None] = lambda *_: None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._config, self._month, self._today, self._video = config, spent_usd_this_month, spent_usd_today, video_refusal
        self._clock = clock

    @staticmethod
    def from_db(config: BrokerConfig, db: Db, pricing: Pricing) -> GpuWallet:
        def month(provider: str) -> float:
            row = db.rows(
                "SELECT COALESCE(sum(amount_inr), 0) AS s FROM cost_entry WHERE provider_id = %(p)s AND ts >= date_trunc('month', now())",
                {"p": provider},
            )[0]
            return float(row["s"]) / pricing.fx()

        def today() -> float:
            # Every GPU the studio paid for today (UTC): the broker's rented pods and Modal's GPU seconds.
            ids = list(dict.fromkeys([*config.order, *config.monthly_cap_usd])) or ["-"]
            row = db.rows(
                """
                SELECT COALESCE(sum(amount_inr), 0) AS s FROM cost_entry
                WHERE (provider_id = ANY(%(ps)s) OR provider_id LIKE 'modal%%')
                  AND ts >= (date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')
                """,
                {"ps": ids},
            )[0]
            return float(row["s"]) / pricing.fx()

        guard = BudgetGuard(db, pricing)

        def video(short_id: uuid.UUID, estimate_usd: float, reserved_usd: float, strict: bool) -> str | None:
            fx = Decimal(repr(pricing.fx()))
            return guard.video_refusal(short_id, Decimal(repr(estimate_usd)) * fx, "this GPU rental", Decimal(repr(reserved_usd)) * fx, strict)

        return GpuWallet(config, month, today, video)

    def video_refusal(self, short_id: uuid.UUID, estimate_usd: float, reserved_usd: float = 0.0, strict: bool = False) -> str | None:
        """None when spent + reserved + this rental fits the video's (or Dream Short's) own cap, else the reason. reserved_usd: what its
        running pod has cost so far and is not booked yet. Counts every booked attempt, aborted pods included."""
        return self._video(short_id, estimate_usd, reserved_usd, strict)

    def spent_today_usd(self) -> float:
        """Booked GPU spend today (UTC), USD."""
        return self._today()

    def daily_cap_usd(self) -> float:
        return self._config.daily_cap_usd

    def daily_refusal(self, estimate_usd: float, running_usd: float) -> str | None:
        """None when a rental of about estimate_usd fits under today's cap, else the reason. running_usd: what the pod that is
        on now has cost so far (not booked yet)."""
        cap = self._config.daily_cap_usd
        if cap <= 0:
            return None
        spent = self.spent_today_usd() + max(0.0, running_usd)
        if spent + estimate_usd > cap:
            return _limit_words(DAILY_CAP, cap, spent, estimate_usd, "at 00:00 UTC (5:30 am India time)")
        return None

    def remaining_usd(self, provider: str) -> float:
        left = self._config.cap_usd(provider) - self._month(provider)
        if self._config.total_cap_usd > 0:
            total_spent = sum(self._month(p) for p in self._config.monthly_cap_usd)
            left = min(left, self._config.total_cap_usd - total_spent)
        return left

    def refusal(self, provider: str, estimate_usd: float) -> str | None:
        """None when the estimate fits, else the reason (shown in the routing decision)."""
        cap = self._config.cap_usd(provider)
        if cap <= 0:
            return f"blocked: no monthly cap set (pricing.gpuBroker.providers.{provider}.monthlyCapUsd is 0)"
        why = self.monthly_refusal(provider, estimate_usd)
        if why is not None:
            return why
        return self.daily_refusal(estimate_usd, 0.0)  # a new rental only starts when no pod is on, so nothing runs unbooked

    def monthly_refusal(self, provider: str, estimate_usd: float) -> str | None:
        """None when the provider's monthly limit and the all-GPU monthly limit both have room for the estimate, else plain words."""
        resets = _month_reset(self._clock())
        cap, spent = self._config.cap_usd(provider), self._month(provider)
        if cap - spent < estimate_usd:
            return _limit_words(f"This month's {NAMES.get(provider, provider)} limit", cap, spent, estimate_usd, resets)
        total = self._config.total_cap_usd
        if total > 0:
            all_spent = sum(self._month(p) for p in self._config.monthly_cap_usd)
            if total - all_spent < estimate_usd:
                return _limit_words("This month's limit for all rented GPUs", total, all_spent, estimate_usd, resets)
        return None

    def cap_refusal(self, estimate_usd: float, running_usd: float = 0.0, pod_on: bool = False) -> str | None:
        """Checked BEFORE the owner is asked to approve a GPU step (observation B): None when a rental of about estimate_usd could start
        somewhere, else why not in plain words. With a pod already on (pod_on), only today's limit matters (no new rental)."""
        daily = self.daily_refusal(estimate_usd, running_usd)
        if daily is not None or pod_on:
            return daily
        open_ = [p for p in self._config.order if self._config.cap_usd(p) > 0]
        if not open_:
            return "No GPU provider has a monthly limit above $0 (pricing.gpuBroker.providers in config/providers.yaml), so nothing can be rented."
        reasons = [self.monthly_refusal(p, estimate_usd) for p in open_]
        return None if any(r is None for r in reasons) else reasons[0]
