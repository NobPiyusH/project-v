"""Version stamp on what the owner can edit (script lines, shot prompts, shot sources), like InVideo's state_token.

Every read of a video's script or shot plan carries `revision`; every edit and every redo states the revision it was based on. When the
stored revision has moved on, the request is refused with `revision_conflict` and the current text, so the dashboard can show it and the
owner can rebuild the request. A caller that sends no revision (an old dashboard page) is still allowed, with a warning in the log.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

log = logging.getLogger(__name__)


class RevisionConflictError(RuntimeError):
    """The request was based on an older revision. Refused before anything is saved or spent."""

    def __init__(self, video_id: uuid.UUID, based_on: int, current: int, what: str):
        super().__init__(f"{what} was based on revision {based_on}, but the script or shot plan is now at revision {current}. "
                         "Reload, check the current text and try again.")
        self.video_id, self.based_on, self.current, self.what = video_id, based_on, current, what
        self.snapshot: Any = None  # the current text, filled in by the route that knows what the owner was editing

    def payload(self) -> dict[str, Any]:
        return {"error": "revision_conflict", "message": str(self), "revision": self.current, "basedOn": self.based_on,
                "current": self.snapshot}


def current(db: Any, video_id: uuid.UUID) -> int:
    rows = db.rows("SELECT content_revision FROM video WHERE id = %(v)s", {"v": video_id})
    if not rows:
        raise LookupError(f"No video {video_id}")
    return int(rows[0]["content_revision"])


def bump(db: Any, video_id: uuid.UUID) -> int:
    """The content changed (a new script version, a new shot plan, applied prompt suggestions): older revisions are stale now."""
    rows = db.rows("UPDATE video SET content_revision = content_revision + 1 WHERE id = %(v)s RETURNING content_revision", {"v": video_id})
    return int(rows[0]["content_revision"]) if rows else 0


def _parse(based_on: Any) -> int | None:
    if based_on is None or isinstance(based_on, bool):
        return None
    try:
        return int(based_on)
    except (TypeError, ValueError):
        return None


def bump_if(db: Any, video_id: uuid.UUID, based_on: Any, what: str) -> int:
    """An owner edit: compare-and-swap. Call inside the edit's transaction, after the edit, so a conflict rolls the edit back."""
    n = _parse(based_on)
    if n is None:
        log.warning("revision_missing video=%s what=%s (old caller: edit allowed)", video_id, what)
        return bump(db, video_id)
    rows = db.rows("UPDATE video SET content_revision = content_revision + 1 WHERE id = %(v)s AND content_revision = %(n)s "
                   "RETURNING content_revision", {"v": video_id, "n": n})
    if rows:
        return int(rows[0]["content_revision"])
    raise RevisionConflictError(video_id, n, current(db, video_id), what)


def require(db: Any, video_id: uuid.UUID, based_on: Any, what: str) -> int:
    """A redo: the stored revision must still be the one the owner saw. Returns the revision the worker will run."""
    cur = current(db, video_id)
    n = _parse(based_on)
    if n is None:
        log.warning("revision_missing video=%s what=%s (old caller: redo allowed at revision %d)", video_id, what, cur)
        return cur
    if n != cur:
        raise RevisionConflictError(video_id, n, cur, what)
    return cur
