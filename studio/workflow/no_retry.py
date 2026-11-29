"""Refusals that a retry cannot change fail the activity at once (observation N, 29 Nov 2026): a GPU rental refused by a cap was retried 10
times before the stage failed. Such an error becomes a non-retryable Temporal ApplicationError that keeps its plain message."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from studio.gpu.broker.broker import NoGpuAvailableError


def call(fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    except NoGpuAvailableError as exc:
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(str(exc), type="NoGpuAvailableError", non_retryable=True) from exc
