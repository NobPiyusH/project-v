"""The control-activity side of a stamped paid redo (see studio/video/revision.py, attempts.py and studio/ledger/quote.py).

A redo started by the owner carries a stamp: {attemptId, revision, kind, quoteHash}. Before anything is rented or called, the request
activity checks that the revision is still current and that the job about to run hashes to the quote the owner saw; the request the media
worker receives then carries exactly that revision, attempt ID and quote. The save activity closes the attempt with the provider that really
answered and tags the cost and routing rows it wrote.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any

from studio.ledger.quote import QuoteChangedError, quote_hash
from studio.video import revision as revisions
from studio.video.attempts import Attempts

log = logging.getLogger(__name__)

QUOTE_CHANGED = ("The details that set the price changed after the estimate (revision, provider, model, references, length or number of "
                 "takes). Nothing was spent: check the new estimate and start the redo again.")


def _refuse(db: Any, stamp: dict[str, Any], error: Exception, kind: str) -> Exception:
    """A refusal the workflow must not retry (Temporal reads the ApplicationError type)."""
    Attempts(db).finish(stamp["attemptId"], "FAILED", error=str(error))
    try:
        from temporalio.exceptions import ApplicationError
    except ImportError:  # pragma: no cover - temporalio is a studio dependency
        return error
    return ApplicationError(str(error), type=kind, non_retryable=True)


def check(db: Any, video_id: uuid.UUID, stamp: dict[str, Any], what: str,
          planned: Callable[[int], dict[str, Any]] | None) -> tuple[int, str | None]:
    """Before any side effect: the revision must still be current and the planned job must match the quote. Returns (revision, plan hash)."""
    try:
        rev = revisions.require(db, video_id, stamp.get("revision"), what)
    except revisions.RevisionConflictError as e:
        raise _refuse(db, stamp, e, "RevisionConflict") from e
    planned_hash = None if planned is None else quote_hash(planned(rev))
    want = stamp.get("quoteHash")
    if want and planned_hash is not None and want != planned_hash:
        log.warning("quote_changed attempt=%s quoted=%s now=%s", stamp.get("attemptId"), want, planned_hash)
        raise _refuse(db, stamp, QuoteChangedError(QUOTE_CHANGED), "QuoteChanged")
    if not want:
        log.warning("quote_missing attempt=%s (old caller: redo allowed)", stamp.get("attemptId"))
    return rev, planned_hash


def stamp_request(db: Any, request: dict[str, Any], stamp: dict[str, Any], rev: int, planned_hash: str | None,
                  actual_fields: dict[str, Any] | None, provider: str | None, estimate_inr: float | None,
                  on_mismatch: Callable[[], None] | None = None) -> dict[str, Any]:
    """After the request is built: it must hash like the plan (else it is refused, the pod released). The worker gets the stamp."""
    actual = None if actual_fields is None else quote_hash(actual_fields)
    if planned_hash is not None and actual != planned_hash:
        log.error("quote_mismatch attempt=%s planned=%s built=%s", stamp.get("attemptId"), planned_hash, actual)
        if on_mismatch is not None:
            on_mismatch()
        raise _refuse(db, stamp, QuoteChangedError(QUOTE_CHANGED), "QuoteChanged")
    Attempts(db).running(stamp["attemptId"], provider, actual, estimate_inr)
    return {**request, "revision": rev, "attemptId": stamp["attemptId"], "quoteHash": actual}


STAGE_OF = {"shot": "KEYFRAMES", "clip_draft": "DRAFT_GEN", "clip_final": "FINAL_GEN", "voice": "NARRATION"}


def finish(db: Any, video_id: uuid.UUID, stamp: dict[str, Any], request: dict[str, Any] | None, result: dict[str, Any] | None,
           error: str | None) -> None:
    """Closes the attempt. On success it also tags what the attempt wrote: its cost rows get the attempt id and the provider requested
    (provider_id already names the provider billed), its routing rows get the provider that really answered."""
    attempt_id = stamp.get("attemptId")
    if not attempt_id:
        return
    attempts = Attempts(db)
    if error is not None or result is None:
        attempts.finish(attempt_id, "FAILED", error=error or "No result")
        return
    row = attempts.get(attempt_id)
    fallback = None if request is None else request.get("provider") or request.get("voiceProvider")
    outputs = result.get("results") or result.get("clips") or []
    used = used_of(outputs, fallback) if outputs else (result.get("model") or fallback)
    attempts.finish(attempt_id, "SUCCEEDED", None if used is None else str(used)[:200], job_id_of(result))
    if row is None:
        return
    record_used(db, video_id, STAGE_OF.get(str(stamp.get("kind")), ""), None if used is None else str(used), row["created_at"])
    db.execute("UPDATE cost_entry SET attempt_id = %(a)s, provider_requested = %(p)s WHERE video_id = %(v)s AND attempt_id IS NULL "
               "AND ts >= %(t)s", {"a": row["id"], "p": row["provider_requested"], "v": video_id, "t": row["created_at"]})


def record_used(db: Any, video_id: uuid.UUID, stage: str, provider_used: str | None, since: Any) -> None:
    """Rule 6 plus: the routing rows of this run also name the provider that answered, not only the one the router asked for."""
    if provider_used:
        db.execute("UPDATE routing_decision SET provider_used = %(u)s WHERE video_id = %(v)s AND stage = %(s)s AND provider_used IS NULL "
                   "AND created_at >= %(t)s", {"u": provider_used[:200], "v": video_id, "s": stage, "t": since})


def used_of(outputs: list[dict[str, Any]], fallback: str | None = None) -> str | None:
    """'gemini_api:model-x' style names of the providers that produced outputs, de-duplicated."""
    names: list[str] = []
    for o in outputs:
        if not o.get("uri"):
            continue
        p, m = o.get("provider") or fallback, o.get("model") or o.get("mode")
        name = f"{p}:{m}" if p and m else p or m
        if name and name not in names:
            names.append(str(name))
    return ", ".join(names) if names else fallback


def job_id_of(result: dict[str, Any]) -> str | None:
    """The provider's own job id, when the worker reports one (a pod id or a provider request id)."""
    ids = [str(x) for x in [result.get("providerJobId"), *[o.get("providerJobId") for o in
                                                          (result.get("results") or result.get("clips") or result.get("lines") or [])]] if x]
    return ", ".join(dict.fromkeys(ids))[:400] if ids else None
