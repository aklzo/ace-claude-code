"""コンパイル本番版のテスト(候補セクション・件数上限・pinned警告。docs/governance.md)。"""

from compile_skill import CANDIDATE_LIMIT, compile_playbook
from curator_merge import apply_operations
from governance_gate import run_gate
from test_curator_merge import insert_bullet


class TestCompile:
    def test_active_bullets_in_sections(self, conn):
        insert_bullet(conn, "b0001", "本番の知見", section="pitfalls", status="active")
        md, warnings = compile_playbook(conn)
        assert "## pitfalls" in md and "`b0001` 本番の知見" in md
        assert "候補(試験運用中)" not in md
        assert warnings == []

    def test_candidate_section_is_labeled(self, conn):
        insert_bullet(conn, "b0001", "検証中の知見", status="candidate")
        md, _ = compile_playbook(conn)
        assert "## 候補(試験運用中)" in md
        assert "`b0001` [pitfalls] 検証中の知見" in md

    def test_candidate_limit_keeps_top_scored(self, conn):
        for i in range(CANDIDATE_LIMIT + 5):
            insert_bullet(conn, f"b{i+1:04d}", f"候補その{i+1}", status="candidate",
                          helpful=i)  # 後のものほど高スコア
        md, _ = compile_playbook(conn)
        listed = [line for line in md.splitlines() if line.startswith("- `b") and "[pitfalls]" in line]
        assert len(listed) == CANDIDATE_LIMIT
        assert f"候補その{CANDIDATE_LIMIT + 5}" in md  # 最高スコアは載る
        assert "候補その1\n" not in md  # 最低スコアは切り捨て

    def test_pruned_bullets_are_not_compiled(self, conn):
        insert_bullet(conn, "b0001", "削除済みの知見", status="pruned")
        md, _ = compile_playbook(conn)
        assert "削除済みの知見" not in md

    def test_pinned_harmful_warning(self, conn):
        insert_bullet(conn, "b0001", "疑わしいpinnedルール", status="active",
                      provenance="human", pinned=1, harmful=2)
        md, warnings = compile_playbook(conn)
        assert len(warnings) == 1 and "b0001" in warnings[0]
        assert "pinnedブレットへの警告" in md

    def test_no_warning_below_threshold(self, conn):
        insert_bullet(conn, "b0001", "健全なpinnedルール", status="active",
                      provenance="human", pinned=1, harmful=1)
        _, warnings = compile_playbook(conn)
        assert warnings == []


class TestLifecycleIntegration:
    """複数の疑似セッションを回すライフサイクル統合テスト(Phase 5 完了条件)。"""

    def test_candidate_to_active_lifecycle(self, conn):
        # セッション1: 新知見がcandidateとして入り、候補セクションに表示される
        apply_operations(conn, "s1", [{"type": "add", "section": "testing",
                                       "content": "モックのタイムアウトを明示的に設定する"}])
        run_gate(conn, "s1")
        md, _ = compile_playbook(conn)
        assert "候補(試験運用中)" in md and "モックのタイムアウト" in md
        assert "## testing" not in md  # まだ本番ではない

        # セッション2〜4: helpfulの実績が閾値に達し昇格、本番セクションへ移る
        bullet_id = conn.execute("SELECT id FROM playbook_bullets").fetchone()["id"]
        for s in ("s2", "s3", "s4"):
            apply_operations(conn, s, [{"type": "mark_helpful", "target_bullet_id": bullet_id}])
        summary = run_gate(conn, "s4")
        assert summary["promoted"] == [bullet_id]
        md, _ = compile_playbook(conn)
        assert "## testing" in md
        assert "候補(試験運用中)" not in md

    def test_harmful_candidate_lifecycle(self, conn):
        # セッション1: 誤った知見がcandidateに入る
        apply_operations(conn, "s1", [{"type": "add", "content": "誤誘導する知見"}])
        bullet_id = conn.execute("SELECT id FROM playbook_bullets").fetchone()["id"]
        # セッション2〜3: 誤誘導と評価されプルーニングが発動する
        for s in ("s2", "s3"):
            apply_operations(conn, s, [{"type": "mark_harmful", "target_bullet_id": bullet_id}])
        summary = run_gate(conn, "s3")
        assert summary["pruned"] == [bullet_id]
        md, _ = compile_playbook(conn)
        assert "誤誘導する知見" not in md
