"""One ID per paid attempt (InVideo-style idempotency keys).

A paid redo (shot pictures, clips, voice lines) is written here, with its attempt ID and idempotency key, BEFORE anything is dispatched.
- The same request again (a double click, a dropped response, a page refreshed while it runs) reconnects to the attempt that is still
  running for the same targets, revision and options: no second workflow, no second bill.
- A client idempotency key always answers with the attempt it first created, finished or not.
- A deliberate new take (the previous one finished) gets a new attempt ID with take + 1, linked to the same shots or lines.
The control activities move the row to RUNNING (with the provider requested and the quote), then SUCCEEDED or FAILED (with the provider
that really answered and, when known, its job ID).
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

ACTIVE = ("REQUESTED", "RUNNING")
STALE_HOURS = 6  # the longest a redo may run (schedule-to-close of the media activities); older "active" rows are expired


@dataclass
class Attempt:
    id: uuid.UUID
    workflow_id: str
    take: int
    status: str
    revision: int
    reconnected: bool

    def json(self) -> dict[str, Any]:
        return {"attemptId": str(self.id), "workflowId": self.workflow_id, "take": self.take, "status": self.status,
                "revision": self.revision, "reconnected": self.reconnected}


def _params_key(params: Any) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:16]


class Attempts:
    def __init__(self, db: Any):
        self.db = db

    def begin(self, video_id: uuid.UUID, kind: str, targets: list[Any], revision: int, params: Any, client_key: str | None,
              workflow_prefix: str) -> Attempt:
        """The attempt to run: an existing one (reconnected=True) or a new row. Never starts anything itself."""
        target_ids = sorted(str(t) for t in targets)
        target_key = ",".join(target_ids)
        pk = _params_key(params)
        self.db.execute("UPDATE paid_attempt SET status = 'EXPIRED', updated_at = now(), finished_at = now() "
                        "WHERE video_id = %(v)s AND status IN ('REQUESTED', 'RUNNING') "
                        "AND created_at < now() - make_interval(hours => %(h)s)", {"v": video_id, "h": STALE_HOURS})
        key = None if client_key is None or not str(client_key).strip() else f"client:{str(client_key).strip()[:200]}"
        found = self._existing(video_id, kind, target_key, revision, pk, key)
        if found is not None:
            return found
        take = 1 + int(self.db.rows("SELECT count(*) AS n FROM paid_attempt WHERE video_id = %(v)s AND kind = %(k)s AND target_key = %(t)s",
                                    {"v": video_id, "k": kind, "t": target_key})[0]["n"])
        aid = uuid.uuid4()
        workflow_id = f"{workflow_prefix}-{video_id}-{aid}"
        idem = key or f"auto:{kind}:{video_id}:{target_key}:{revision}:{pk}:{take}"
        rows = self.db.rows(
            "INSERT INTO paid_attempt (id, video_id, kind, target_key, target_ids, revision, params_key, idempotency_key, take, workflow_id) "
            "VALUES (%(id)s, %(v)s, %(k)s, %(t)s, CAST(%(ids)s AS jsonb), %(r)s, %(p)s, %(i)s, %(take)s, %(wf)s) "
            "ON CONFLICT DO NOTHING RETURNING id",
            {"id": aid, "v": video_id, "k": kind, "t": target_key, "ids": json.dumps(target_ids), "r": revision, "p": pk, "i": idem,
             "take": take, "wf": workflow_id})
        if not rows:  # a concurrent identical request won the race: join it
            found = self._existing(video_id, kind, target_key, revision, pk, key)
            if found is None:
                found = self._existing(video_id, kind, target_key, revision, pk, idem)
            if found is None:
                raise RuntimeError("Another request for the same redo is being set up; try again in a moment")
            return found
        log.info("paid_attempt_created video=%s kind=%s attempt=%s take=%d revision=%d", video_id, kind, aid, take, revision)
        return Attempt(aid, workflow_id, take, "REQUESTED", revision, False)

    def _existing(self, video_id: uuid.UUID, kind: str, target_key: str, revision: int, pk: str, key: str | None) -> Attempt | None:
        if key is not None:
            rows = self.db.rows("SELECT id, workflow_id, take, status, revision FROM paid_attempt WHERE idempotency_key = %(i)s", {"i": key})
            if rows:
                r = rows[0]
                log.info("paid_attempt_reconnected attempt=%s by idempotency key", r["id"])
                return Attempt(r["id"], r["workflow_id"], int(r["take"]), r["status"], int(r["revision"]), True)
        rows = self.db.rows("SELECT id, workflow_id, take, status, revision FROM paid_attempt WHERE video_id = %(v)s AND kind = %(k)s "
                            "AND target_key = %(t)s AND revision = %(r)s AND params_key = %(p)s AND status IN ('REQUESTED', 'RUNNING') "
                            "ORDER BY created_at DESC LIMIT 1", {"v": video_id, "k": kind, "t": target_key, "r": revision, "p": pk})
        if not rows:
            return None
        r = rows[0]
        log.info("paid_attempt_reconnected attempt=%s (same redo still %s)", r["id"], r["status"])
        return Attempt(r["id"], r["workflow_id"], int(r["take"]), r["status"], int(r["revision"]), True)

    def started(self, attempt_id: uuid.UUID, ok: bool, error: str | None = None) -> None:
        """After the workflow start: a failed start frees the slot so the owner can simply try again."""
        if not ok:
            self.finish(attempt_id, "FAILED", error=error)

    def running(self, attempt_id: Any, provider_requested: str | None, quote_hash: str | None, estimate_inr: float | None) -> None:
        self.db.execute("UPDATE paid_attempt SET status = 'RUNNING', provider_requested = %(p)s, quote_hash = COALESCE(%(q)s, quote_hash), "
                        "estimate_inr = %(e)s, updated_at = now() WHERE id = %(id)s AND status IN ('REQUESTED', 'RUNNING')",
                        {"p": provider_requested, "q": quote_hash, "e": estimate_inr, "id": uuid.UUID(str(attempt_id))})

    def finish(self, attempt_id: Any, status: str, provider_used: str | None = None, job_id: str | None = None,
               error: str | None = None) -> None:
        self.db.execute("UPDATE paid_attempt SET status = %(s)s, provider_used = COALESCE(%(u)s, provider_used), "
                        "provider_job_id = COALESCE(%(j)s, provider_job_id), error = %(e)s, updated_at = now(), finished_at = now() "
                        "WHERE id = %(id)s AND status IN ('REQUESTED', 'RUNNING')",
                        {"s": status, "u": provider_used, "j": job_id, "e": None if error is None else error[:400],
                         "id": uuid.UUID(str(attempt_id))})

    def for_video(self, video_id: uuid.UUID) -> list[dict[str, Any]]:
        return self.db.rows("SELECT id, kind, target_ids, revision, take, status, workflow_id, quote_hash, estimate_inr, provider_requested, "
                            "provider_used, provider_job_id, error, created_at, finished_at FROM paid_attempt WHERE video_id = %(v)s "
                            "ORDER BY created_at DESC", {"v": video_id})

    def get(self, attempt_id: Any) -> dict[str, Any] | None:
        rows = self.db.rows("SELECT * FROM paid_attempt WHERE id = %(id)s", {"id": uuid.UUID(str(attempt_id))})
        return rows[0] if rows else None


def record_rejected(db: Any, video_id: uuid.UUID, kind: str, reason: str | None, shot_id: Any = None, line_index: int | None = None,
                    asset_id: Any = None, attempt_id: Any = None) -> None:
    """A take the owner turned down, with the reason (Gennie: most first takes are rejected; the misses are part of the real cost)."""
    why = (reason or "").strip() or "Owner asked for a new take (no reason given)"
    db.execute("INSERT INTO rejected_take (id, video_id, kind, shot_id, line_index, asset_id, attempt_id, reason) "
               "VALUES (%(id)s, %(v)s, %(k)s, %(s)s, %(l)s, %(a)s, %(at)s, %(r)s)",
               {"id": uuid.uuid4(), "v": video_id, "k": kind, "s": None if shot_id is None else uuid.UUID(str(shot_id)), "l": line_index,
                "a": None if asset_id is None else uuid.UUID(str(asset_id)), "at": None if attempt_id is None else uuid.UUID(str(attempt_id)),
                "r": why[:1000]})
