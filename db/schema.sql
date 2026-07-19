-- ACE Playbook スキーマ(設計の正本)
-- 詳細な設計意図は docs/data-model.md を参照。
--
-- 実行時のDB実体は利用側プロジェクトの .claude/ace/playbook.db に作られる
-- (docs/data-model.md「DBの配置と接続時の約束」参照)。
-- 接続ごとに PRAGMA foreign_keys=ON と busy_timeout の設定が必要
-- (SQLiteはFKをデフォルトで強制しないため。journal_mode=WALはDBに永続化される)。

PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS playbook_bullets (
    id              TEXT PRIMARY KEY,
    section         TEXT NOT NULL,
    content         TEXT NOT NULL,
    helpful_count   INTEGER NOT NULL DEFAULT 0,
    harmful_count   INTEGER NOT NULL DEFAULT 0,
    embedding       BLOB,  -- 将来の埋め込み用。v1では未使用(docs/data-model.md「重複判定」参照)
    status          TEXT NOT NULL DEFAULT 'candidate' CHECK (
        status IN ('candidate', 'active', 'pruned')
    ),
    provenance      TEXT NOT NULL CHECK (provenance IN ('human', 'curator')),
    pinned          INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TRIGGER IF NOT EXISTS trg_bullets_updated_at
AFTER UPDATE ON playbook_bullets
BEGIN
    UPDATE playbook_bullets SET updated_at = datetime('now') WHERE id = NEW.id;
END;

CREATE TABLE IF NOT EXISTS playbook_deltas (
    delta_id            TEXT PRIMARY KEY,
    session_id          TEXT,
    timestamp           TEXT NOT NULL DEFAULT (datetime('now')),
    operation_type      TEXT NOT NULL CHECK (
        operation_type IN ('add', 'update_counter', 'promote', 'prune', 'dedup_merge', 'human_note')
    ),
    target_bullet_id    TEXT,
    payload             TEXT NOT NULL,
    source              TEXT NOT NULL CHECK (source IN ('reflector', 'curator', 'human')),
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
    reason          TEXT NOT NULL CHECK (reason IN ('daily', 'promotion', 'manual')),
    content         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bullets_section_status ON playbook_bullets(section, status);
CREATE INDEX IF NOT EXISTS idx_deltas_session ON playbook_deltas(session_id);
CREATE INDEX IF NOT EXISTS idx_obs_session_consumed ON pending_observations(session_id, consumed);
