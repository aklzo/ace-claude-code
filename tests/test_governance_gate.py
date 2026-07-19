"""評価ゲート(昇格・プルーニング)のユニットテスト(docs/governance.md)。"""

from curator_merge import apply_operations
from governance_gate import promote_by_human, run_gate
from test_curator_merge import get_bullet, insert_bullet


def get_deltas_by_type(conn, operation_type):
    return conn.execute(
        "SELECT * FROM playbook_deltas WHERE operation_type = ?", (operation_type,)
    ).fetchall()


class TestPromotion:
    def test_promotes_by_helpful_track_record(self, conn):
        insert_bullet(conn, "b0001", "候補の知見", status="candidate", helpful=3)
        summary = run_gate(conn, "s1")
        assert summary["promoted"] == ["b0001"]
        assert get_bullet(conn, "b0001")["status"] == "active"
        (delta,) = get_deltas_by_type(conn, "promote")
        assert delta["source"] == "curator" and delta["eval_gate_status"] == "passed"

    def test_below_threshold_stays_candidate(self, conn):
        insert_bullet(conn, "b0001", "候補の知見", status="candidate", helpful=2)
        assert run_gate(conn, "s1")["promoted"] == []
        assert get_bullet(conn, "b0001")["status"] == "candidate"

    def test_promotes_by_rederivation_across_two_sessions(self, conn):
        # セッションAで追加、セッションBで同種知見が再導出されdedup_mergeされた
        apply_operations(conn, "sessionA", [{"type": "add", "content": "同じ知見が二度導かれた"}])
        apply_operations(conn, "sessionB", [{"type": "add", "content": "同じ知見が、二度導かれた。"}])
        bullet_id = conn.execute(
            "SELECT id FROM playbook_bullets"
        ).fetchone()["id"]
        summary = run_gate(conn, "sessionB")
        assert summary["promoted"] == [bullet_id]

    def test_rederivation_in_same_session_does_not_promote(self, conn):
        apply_operations(conn, "sessionA", [
            {"type": "add", "content": "同一セッション内で重複した知見"},
            {"type": "add", "content": "同一セッション内で、重複した知見。"},
        ])
        assert run_gate(conn, "sessionA")["promoted"] == []

    def test_promotion_marks_pending_add_delta_passed(self, conn):
        apply_operations(conn, "s1", [{"type": "add", "content": "実績を積む知見"}])
        bullet_id = conn.execute("SELECT id FROM playbook_bullets").fetchone()["id"]
        apply_operations(conn, "s2", [
            {"type": "mark_helpful", "target_bullet_id": bullet_id}] * 3)
        run_gate(conn, "s2")
        add_delta = get_deltas_by_type(conn, "add")[0]
        assert add_delta["eval_gate_status"] == "passed"

    def test_human_promotion(self, conn):
        insert_bullet(conn, "b0001", "人間が確認した知見", status="candidate")
        promote_by_human(conn, "b0001", "s1")
        assert get_bullet(conn, "b0001")["status"] == "active"
        (delta,) = get_deltas_by_type(conn, "promote")
        assert delta["source"] == "human"


class TestPruning:
    def test_candidate_pruned_at_harmful_2(self, conn):
        insert_bullet(conn, "b0001", "有害な候補", status="candidate", harmful=2)
        summary = run_gate(conn, "s1")
        assert summary["pruned"] == ["b0001"]
        assert get_bullet(conn, "b0001")["status"] == "pruned"
        (delta,) = get_deltas_by_type(conn, "prune")
        assert delta["source"] == "curator"

    def test_candidate_survives_harmful_1(self, conn):
        insert_bullet(conn, "b0001", "候補", status="candidate", harmful=1)
        assert run_gate(conn, "s1")["pruned"] == []

    def test_active_pruned_when_harmful_dominates(self, conn):
        insert_bullet(conn, "b0001", "有害化した本番ブレット", status="active", helpful=2, harmful=3)
        assert run_gate(conn, "s1")["pruned"] == ["b0001"]

    def test_active_survives_when_helpful_dominates(self, conn):
        insert_bullet(conn, "b0001", "有用な本番ブレット", status="active", helpful=5, harmful=3)
        assert run_gate(conn, "s1")["pruned"] == []

    def test_pinned_is_never_pruned(self, conn):
        insert_bullet(conn, "b0001", "人間のルール", status="active",
                      provenance="human", pinned=1, helpful=0, harmful=10)
        assert run_gate(conn, "s1")["pruned"] == []
        assert get_bullet(conn, "b0001")["status"] == "active"

    def test_prune_marks_pending_delta_rejected(self, conn):
        apply_operations(conn, "s1", [{"type": "add", "content": "後に有害と判明する知見"}])
        bullet_id = conn.execute("SELECT id FROM playbook_bullets").fetchone()["id"]
        apply_operations(conn, "s2", [
            {"type": "mark_harmful", "target_bullet_id": bullet_id}] * 2)
        run_gate(conn, "s2")
        add_delta = get_deltas_by_type(conn, "add")[0]
        assert add_delta["eval_gate_status"] == "rejected"
