"""スナップショット・復元・セッション無効化のテスト(docs/governance.md「ロールバック」)。"""

import json

from curator_merge import apply_operations
from governance_gate import run_gate
from snapshot import invalidate_session, maybe_daily_snapshot, restore_snapshot, save_snapshot
from test_curator_merge import get_bullet, insert_bullet


class TestSaveAndDaily:
    def test_save_snapshot_serializes_bullets(self, conn):
        insert_bullet(conn, "b0001", "知見A", helpful=2)
        snap_id = save_snapshot(conn, "manual")
        row = conn.execute(
            "SELECT reason, content FROM playbook_snapshots WHERE snapshot_id = ?", (snap_id,)
        ).fetchone()
        assert row["reason"] == "manual"
        bullets = json.loads(row["content"])
        assert bullets[0]["id"] == "b0001" and bullets[0]["helpful_count"] == 2

    def test_daily_snapshot_is_idempotent_per_day(self, conn):
        assert maybe_daily_snapshot(conn) is not None
        assert maybe_daily_snapshot(conn) is None  # 同日2回目は保存しない


class TestRestore:
    def test_restore_reverts_fields_and_prunes_new_bullets(self, conn):
        insert_bullet(conn, "b0001", "元の内容", status="active", helpful=1)
        snap_id = save_snapshot(conn, "manual")

        # スナップショット後の変化: カウンター変化・降格、新規ブレット追加
        with conn:
            conn.execute(
                "UPDATE playbook_bullets SET helpful_count = 9, status = 'pruned' WHERE id = 'b0001'"
            )
        insert_bullet(conn, "b0002", "後から入った知見", status="candidate")

        summary = restore_snapshot(conn, snap_id)
        b1, b2 = get_bullet(conn, "b0001"), get_bullet(conn, "b0002")
        assert b1["helpful_count"] == 1 and b1["status"] == "active"
        assert b2["status"] == "pruned"  # 物理削除ではなくソフトデリート
        assert summary["reverted"] == ["b0001"] and summary["pruned"] == ["b0002"]
        # 復元前の状態がmanualスナップショットとして自動保存されている
        backup = conn.execute(
            "SELECT content FROM playbook_snapshots WHERE snapshot_id = ?",
            (summary["backup_snapshot_id"],),
        ).fetchone()
        assert any(b["helpful_count"] == 9 for b in json.loads(backup["content"]))
        # ソフトデリートは prune delta として監査ログに残る
        (delta,) = conn.execute(
            "SELECT * FROM playbook_deltas WHERE operation_type = 'prune'"
        ).fetchall()
        assert delta["target_bullet_id"] == "b0002" and delta["source"] == "human"

    def test_restore_never_touches_pinned_human_bullets(self, conn):
        snap_id = save_snapshot(conn, "manual")  # 空の状態
        insert_bullet(conn, "b0001", "人間のルール", provenance="human", pinned=1)
        summary = restore_snapshot(conn, snap_id)
        assert get_bullet(conn, "b0001")["status"] == "active"  # 消されない
        assert summary["skipped_pinned"] == ["b0001"]


class TestInvalidateSession:
    def test_invalidate_reverses_session_operations(self, conn):
        insert_bullet(conn, "b0001", "既存の知見", helpful=1)
        apply_operations(conn, "bad-session", [
            {"type": "add", "content": "信頼できないセッション由来の知見"},
            {"type": "mark_helpful", "target_bullet_id": "b0001"},
            {"type": "mark_harmful", "target_bullet_id": "b0001"},
        ])
        added_id = conn.execute(
            "SELECT id FROM playbook_bullets WHERE status = 'candidate'"
        ).fetchone()["id"]

        summary = invalidate_session(conn, "bad-session")
        assert len(summary["undone"]) == 3
        assert get_bullet(conn, added_id)["status"] == "pruned"
        b1 = get_bullet(conn, "b0001")
        assert b1["helpful_count"] == 1 and b1["harmful_count"] == 0
        statuses = [r["eval_gate_status"] for r in conn.execute(
            "SELECT eval_gate_status FROM playbook_deltas WHERE session_id = 'bad-session'"
        )]
        assert statuses == ["rejected"] * 3

    def test_invalidate_reverts_promotion(self, conn):
        insert_bullet(conn, "b0001", "昇格した知見", status="candidate", helpful=3)
        run_gate(conn, "bad-session")
        assert get_bullet(conn, "b0001")["status"] == "active"
        invalidate_session(conn, "bad-session")
        assert get_bullet(conn, "b0001")["status"] == "candidate"

    def test_invalidate_does_not_undo_human_note(self, conn):
        with conn:
            conn.execute(
                """
                INSERT INTO playbook_bullets (id, section, content, status, provenance, pinned)
                VALUES ('b0001', 'general', '人間の教訓', 'active', 'human', 1)
                """
            )
            conn.execute(
                """
                INSERT INTO playbook_deltas
                    (delta_id, session_id, operation_type, target_bullet_id,
                     payload, source, applied, eval_gate_status)
                VALUES ('d1', 'bad-session', 'human_note', 'b0001', '{}', 'human', 1, 'passed')
                """
            )
        summary = invalidate_session(conn, "bad-session")
        assert summary["undone"] == [] and len(summary["warnings"]) == 1
        assert get_bullet(conn, "b0001")["status"] == "active"
