"""Keeps Windows awake while the studio rents a GPU (observation A, 29 Nov 2026): the laptop slept 6 min into a GPU batch and the pod
stopped itself (Rs 6 lost, no clips). The Claude app keeps it awake only while a Claude turn runs.

A thread in the control-plane worker checks once a minute whether a GPU stage is running (KEYFRAMES, DRAFT_GEN, FINAL_GEN, UPSCALE) or a
pod lease is open and beating (clip and shot redos, Dream Shorts); while so it asks Windows to stay awake with SetThreadExecutionState
(ES_CONTINUOUS | ES_SYSTEM_REQUIRED, the screen may still turn off) and clears the request afterwards. The request belongs to the thread
that made it, so one thread owns it. Elsewhere than Windows it does nothing."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
GPU_STAGES = ("KEYFRAMES", "DRAFT_GEN", "FINAL_GEN", "UPSCALE")
BEAT_MINUTES = 30  # an open lease counts only while its pod is beating (a stale lease left behind must not keep the laptop up for ever)


def gpu_busy(db: Any) -> bool:
    """True while a GPU stage runs or a studio pod lease is open and recently beating."""
    rows = db.rows(
        """
        SELECT (SELECT count(*) FROM stage_run WHERE status = 'RUNNING' AND stage = ANY(%(s)s))
             + (SELECT count(*) FROM gpu_pod_lease WHERE released_at IS NULL
                AND COALESCE(heartbeat_at, created_at) > now() - make_interval(mins => %(m)s)) AS n
        """,
        {"s": list(GPU_STAGES), "m": BEAT_MINUTES},
    )
    return bool(rows and rows[0]["n"] > 0)


def _windows_setter() -> Callable[[int], int] | None:
    if sys.platform != "win32":
        return None
    import ctypes

    return ctypes.windll.kernel32.SetThreadExecutionState  # type: ignore[attr-defined]


class KeepAwake:
    def __init__(self, busy: Callable[[], bool], setter: Callable[[int], int] | None = None, poll_seconds: float = 60):
        self._busy, self._set, self._poll = busy, setter, poll_seconds
        self.awake = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> None:
        """One check, on the owning thread. Never raises."""
        try:
            want = bool(self._busy())
        except Exception as e:  # noqa: BLE001 - an unreadable database keeps the last state; the next tick tries again
            log.debug("keep-awake check failed: %s", e)
            return
        if want == self.awake or self._set is None:
            self.awake = want
            return
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if want else ES_CONTINUOUS
        if self._set(flags) == 0:
            log.warning("Windows refused the keep-awake request (SetThreadExecutionState returned 0)")
            return
        self.awake = want
        log.info("Laptop sleep %s: %s", "blocked" if want else "allowed again", "a GPU stage or pod is running" if want else "no GPU work")

    def start(self) -> None:
        def run() -> None:
            while not self._stop.is_set():
                self.tick()
                self._stop.wait(self._poll)
            if self.awake and self._set is not None:
                self._set(ES_CONTINUOUS)
                self.awake = False

        self._thread = threading.Thread(target=run, name="keep-awake", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def start(db: Any) -> KeepAwake:
    k = KeepAwake(lambda: gpu_busy(db), _windows_setter())
    k.start()
    return k
