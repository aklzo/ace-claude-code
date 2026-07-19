"""Curator(決定的マージ)のユニットテスト。

検証対象(docs/roadmap.md Phase 4 完了条件):
重複判定・pin保護・candidate作成・delta記録。
"""

import json

from curator_merge import apply_operations, find_duplicate, normalize, similarity


def insert_bullet(conn, bullet_id, content, *, section="pitfalls", status="active",
                  provenance="curator", pinned=0, helpful=0, harmful=0):
    with conn:
        conn.execute(
            """
            INSERT INTO playbook_bullets
                (id, section, content, status, provenance, pinned, helpful_count, harmful_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (bullet_id, section, content, status, provenance, pinned, helpful, harmful),
        )


def get_bullet(conn, bullet_id):
    return conn.execute(
        "SELECT * FROM playbook_bullets WHERE id = ?", (bullet_id,)
    ).fetchone()


def get_deltas(conn, session_id):
    return conn.execute(
        "SELECT * FROM playbook_deltas WHERE session_id = ? ORDER BY delta_id", (session_id,)
    ).fetchall()


class TestNormalizeAndSimilarity:
    def test_normalize_removes_whitespace_and_punct(self):
        assert normalize("SQLite への接続は、connect() を使う。") == normalize(
            "SQLiteへの接続はconnectを使う"
        )

    def test_similarity_of_paraphrase_is_high(self):
        a = "SQLiteへの接続は必ずconnect()を使うこと"
        b = "SQLiteへの接続は必ず connect() を使うこと。"
        assert similarity(a, b) >= 0.95

    def test_similarity_of_unrelated_is_low(self):
        assert similarity("フックはhooks.jsonに登録する", "テストはpytestで書く") < 0.5


class TestAdd:
    def test_new_add_creates_candidate_and_delta(self, conn):
        ops = [{"type": "add", "section": "testing", "content": "新しい知見", "evidence": "obs1"}]
        summary = apply_operations(conn, "s1", ops)
        assert len(summary["added"]) == 1
        bullet = get_bullet(conn, summary["added"][0])
        assert bullet["status"] == "candidate"
        assert bullet["provenance"] == "curator"
        assert bullet["pinned"] == 0
        (delta,) = get_deltas(conn, "s1")
        assert delta["operation_type"] == "add"
        assert delta["target_bullet_id"] == bullet["id"]
        assert delta["source"] == "reflector"
        assert delta["eval_gate_status"] == "pending"
        assert delta["applied"] == 1
        assert json.loads(delta["payload"])["content"] == "新しい知見"

    def test_add_without_section_defaults_to_general(self, conn):
        summary = apply_operations(conn, "s1", [{"type": "add", "content": "何か"}])
        assert get_bullet(conn, summary["added"][0])["section"] == "general"

    def test_duplicate_add_increments_counter_not_row(self, conn):
        insert_bullet(conn, "b0001", "SQLiteへの接続は必ずconnect()を使うこと")
        ops = [{"type": "add", "section": "pitfalls",
                "content": "SQLite への接続は、必ず connect() を使うこと。"}]
        summary = apply_operations(conn, "s2", ops)
        assert summary["deduped"] == ["b0001"]
        assert summary["added"] == []
        assert conn.execute("SELECT COUNT(*) FROM playbook_bullets").fetchone()[0] == 1
        assert get_bullet(conn, "b0001")["helpful_count"] == 1
        (delta,) = get_deltas(conn, "s2")
        assert delta["operation_type"] == "dedup_merge"
        assert delta["target_bullet_id"] == "b0001"

    def test_dissimilar_add_is_not_deduped(self, conn):
        insert_bullet(conn, "b0001", "フックはhooks.jsonに登録しないと発火しない")
        summary = apply_operations(
            conn, "s3", [{"type": "add", "content": "テストは失敗の再現から書き始める"}]
        )
        assert summary["added"] == ["b0002"]
        assert summary["deduped"] == []

    def test_pruned_bullets_are_not_dedup_targets(self, conn):
        insert_bullet(conn, "b0001", "同じ内容の知見", status="pruned")
        summary = apply_operations(conn, "s4", [{"type": "add", "content": "同じ内容の知見"}])
        assert summary["added"] == ["b0002"]  # prunedは吸収先にならず新規candidateになる

    def test_empty_content_is_skipped(self, conn):
        summary = apply_operations(conn, "s5", [{"type": "add", "content": "  "}])
        assert summary["added"] == [] and len(summary["skipped"]) == 1
        assert get_deltas(conn, "s5") == []


class TestPinProtection:
    def test_pinned_bullet_absorbs_duplicate_without_content_change(self, conn):
        original = "人間が登録した重要ルールの本文"
        insert_bullet(conn, "b0001", original, provenance="human", pinned=1)
        summary = apply_operations(
            conn, "s1", [{"type": "add", "content": "人間が登録した、重要ルールの本文。"}]
        )
        assert summary["deduped"] == ["b0001"]
        bullet = get_bullet(conn, "b0001")
        assert bullet["content"] == original  # 内容は不変
        assert bullet["pinned"] == 1 and bullet["status"] == "active"  # 存在も不変
        assert bullet["helpful_count"] == 1  # カウンター更新は許可される

    def test_pinned_counter_update_is_allowed(self, conn):
        insert_bullet(conn, "b0001", "pinned ルール", provenance="human", pinned=1)
        apply_operations(conn, "s1", [{"type": "mark_harmful", "target_bullet_id": "b0001"}])
        assert get_bullet(conn, "b0001")["harmful_count"] == 1


class TestCounters:
    def test_mark_helpful_and_harmful(self, conn):
        insert_bullet(conn, "b0001", "何かの知見")
        apply_operations(conn, "s1", [
            {"type": "mark_helpful", "target_bullet_id": "b0001", "evidence": "obs1"},
            {"type": "mark_helpful", "target_bullet_id": "b0001"},
            {"type": "mark_harmful", "target_bullet_id": "b0001"},
        ])
        bullet = get_bullet(conn, "b0001")
        assert bullet["helpful_count"] == 2 and bullet["harmful_count"] == 1
        deltas = get_deltas(conn, "s1")
        assert [d["operation_type"] for d in deltas] == ["update_counter"] * 3

    def test_unknown_target_is_skipped(self, conn):
        summary = apply_operations(
            conn, "s1", [{"type": "mark_helpful", "target_bullet_id": "b9999"}]
        )
        assert len(summary["skipped"]) == 1
        assert get_deltas(conn, "s1") == []


class TestRobustness:
    def test_unknown_type_is_skipped(self, conn):
        summary = apply_operations(conn, "s1", [{"type": "delete_all"}])
        assert len(summary["skipped"]) == 1
        assert conn.execute("SELECT COUNT(*) FROM playbook_deltas").fetchone()[0] == 0

    def test_find_duplicate_prefers_highest_similarity(self, conn):
        insert_bullet(conn, "b0001", "SQLite接続はconnect()を使う")
        insert_bullet(conn, "b0002", "SQLiteへの接続は必ずconnect()を使うこと")
        dup = find_duplicate(conn, "SQLiteへの接続は必ずconnect()を使うこと。")
        assert dup["id"] == "b0002"
