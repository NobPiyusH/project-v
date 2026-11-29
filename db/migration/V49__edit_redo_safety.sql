-- Edit and redo safety (owner approved 29 Nov 2026).
-- 1. A version stamp on what the owner can edit (script lines, shot prompts, shot sources): every edit and every redo states the
--    revision it was based on; a stale one is refused with revision_conflict.
ALTER TABLE video ADD COLUMN content_revision integer NOT NULL DEFAULT 1;

-- 2. One row per paid redo attempt, written before anything is dispatched. A double click or a retried request reconnects to the
--    attempt still running for the same shots and revision; a deliberate new take gets a new row (take + 1) linked to the same shots.
CREATE TABLE paid_attempt (
    id                 uuid PRIMARY KEY,
    video_id           uuid NOT NULL REFERENCES video (id) ON DELETE CASCADE,
    kind               text NOT NULL,              -- shot | clip_draft | clip_final | voice
    target_key         text NOT NULL,              -- the sorted shot ids or line indexes
    target_ids         jsonb NOT NULL,
    revision           integer NOT NULL,
    params_key         text NOT NULL,              -- hash of the other request fields (policy, notes, style)
    idempotency_key    text NOT NULL UNIQUE,
    take               integer NOT NULL,
    status             text NOT NULL DEFAULT 'REQUESTED',  -- REQUESTED | RUNNING | SUCCEEDED | FAILED | EXPIRED
    workflow_id        text NOT NULL,
    quote_hash         text,                       -- 3. the quote the owner saw; the worker request must hash to the same value
    estimate_inr       numeric(12, 4),
    provider_requested text,
    provider_used      text,                       -- 4. the provider that really answered
    provider_job_id    text,
    error              text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    finished_at        timestamptz
);
CREATE UNIQUE INDEX paid_attempt_one_active ON paid_attempt (video_id, kind, target_key, revision, params_key)
    WHERE status IN ('REQUESTED', 'RUNNING');
CREATE INDEX paid_attempt_video_idx ON paid_attempt (video_id, created_at);

-- 4. The provider actually used, next to the one the router asked for.
ALTER TABLE routing_decision ADD COLUMN provider_used text;
ALTER TABLE cost_entry ADD COLUMN provider_requested text;
ALTER TABLE cost_entry ADD COLUMN attempt_id uuid;

-- 5. Every rejected take with its reason (cost per accepted second needs the misses too).
CREATE TABLE rejected_take (
    id          uuid PRIMARY KEY,
    video_id    uuid NOT NULL REFERENCES video (id) ON DELETE CASCADE,
    kind        text NOT NULL,                     -- image | clip | voice
    shot_id     uuid,
    line_index  integer,
    asset_id    uuid,
    attempt_id  uuid,
    reason      text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX rejected_take_video_idx ON rejected_take (video_id);
