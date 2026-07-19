-- ACE Playbook スキーマ
-- 詳細な設計意図は docs/data-model.md を参照

CREATE TABLE IF NOT EXISTS playbook_bullets (
    id              TEXT PRIMARY KEY,
    section         TEXT NOT NULL,
    content         TEXT NOT NULL,
    helpful_count   INTEGER NOT NULL DEFAULT 0,
    harmful_count   INTEGER NOT NULL DEFAULT 0,
    embedding       BLOB,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pruned')),
    provenance      TEXT NOT NULL CHECK (provenance IN ('human', 'curator')),
    pinned          INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS playbook_deltas (
    delta_id            TEXT PRIMARY KEY,
    session_id          TEXT,
    timestamp           TEXT NOT NULL DEFAULT (datetime('now')),
    operation_type      TEXT NOT NULL CHECK (
        operation_type IN ('add', 'update_counter', 'prune', 'dedup_merge', 'human_note')
    ),
    target_bullet_id    TEXT,
    payload             TEXT NOT NULL,
    source              TEXT NOT NULL CHECK (source IN ('reflector', 'human', 'test_failure')),
    applied             INTEGER NOT NULL DEFAULT 0 CHECK (applied IN (0, 1)),
    eval_gate_status    TEXT NOT NULL DEFAULT 'pending' CHECK (
        eval_gate_status IN ('pending', 'passed', 'rejected')
    ),
    FOREIGN KEY (target_bullet_id) REFERENCES playbook_bullets(id)
);

CREATE TABLE IF NOT EXISTS pending_observations (
    obs_id          TEXT PRIMARY KEY,
    session_id      TEXT NOT NULL,
    timestamp       TEXT NOT NULL DEFAULT (datetime('now')),
    source          TEXT NOT NULL CHECK (
        source IN ('post_tool_use', 'user_prompt_submit', 'note_lesson')
    ),
    content         TEXT NOT NULL,
    used_bullet_ids TEXT,
    consumed        INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1))
);

CREATE TABLE IF NOT EXISTS playbook_snapshots (
    snapshot_id     TEXT PRIMARY KEY,
    timestamp       TEXT NOT NULL DEFAULT (datetime('now')),
    reason          TEXT NOT NULL CHECK (reason IN ('daily', 'promotion')),
    content         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bullets_section_status ON playbook_bullets(section, status);
CREATE INDEX IF NOT EXISTS idx_deltas_session ON playbook_deltas(session_id);
CREATE INDEX IF NOT EXISTS idx_obs_session_consumed ON pending_observations(session_id, consumed);
