#!/usr/bin/env python3
"""評価ゲート: 昇格(candidate → active)とプルーニングの決定的な適用。

規則の正本は docs/governance.md(閾値を変える場合はそちらを先に更新すること)。
LLMは使用しない。SessionEnd パイプライン(scripts/session_end.py)から
curator_merge の後に呼ばれるほか、単体でも実行できる。

昇格条件(いずれかを満たしたcandidateをactiveへ):
  1. 独立した再導出: add / dedup_merge のdeltaが2つ以上の異なるセッションに由来する
  2. 候補としての実績: helpful_count が閾値(3)に達した
  3. 人間によるレビュー: --promote <id> による明示昇格

プルーニング規則:
  - candidate: harmful_count >= 2
  - active:    harmful_count >= 3 かつ harmful_count >= helpful_count
  - pinned=1 は対象外(非交渉の原則2。harmful蓄積はコンパイル時の警告レポートに載る)

ゲートの結果は playbook_deltas に promote / prune として記録し、対象ブレットの
pending だった add/dedup_merge deltaの eval_gate_status を passed / rejected に更新する。
"""

import argparse
import json
import sys
import uuid

from ace_paths import connect

PROMOTE_HELPFUL_THRESHOLD = 3
PROMOTE_SESSION_COUNT = 2
CANDIDATE_PRUNE_HARMFUL = 2
ACTIVE_PRUNE_HARMFUL = 3


def _record_delta(conn, session_id, operation_type, target_bullet_id, payload, source):
    conn.execute(
        """
        INSERT INTO playbook_deltas
            (delta_id, session_id, operation_type, target_bullet_id,
             payload, source, applied, eval_gate_status)
        VALUES (?, ?, ?, ?, ?, ?, 1, 'passed')
        """,
        (
            f"d{uuid.uuid4().hex[:12]}",
            session_id,
            operation_type,
            target_bullet_id,
            json.dumps(payload, ensure_ascii=False),
            source,
        ),
    )


def _set_pending_gate_status(conn, bullet_id, status):
    """対象ブレットのpendingなadd/dedup_merge deltaの評価結果を確定させる。"""
    conn.execute(
        """
        UPDATE playbook_deltas SET eval_gate_status = ?
        WHERE target_bullet_id = ? AND eval_gate_status = 'pending'
          AND operation_type IN ('add', 'dedup_merge')
        """,
        (status, bullet_id),
    )


def _distinct_session_count(conn, bullet_id) -> int:
    row = conn.execute(
        """
        SELECT COUNT(DISTINCT session_id) AS n FROM playbook_deltas
        WHERE target_bullet_id = ? AND operation_type IN ('add', 'dedup_merge')
          AND session_id IS NOT NULL
        """,
        (bullet_id,),
    ).fetchone()
    return row["n"]


def run_gate(conn, session_id: str | None = None) -> dict:
    """昇格とプルーニングを1トランザクションで適用し、結果の要約を返す。"""
    summary = {"promoted": [], "pruned": []}
    with conn:
        # 昇格判定(candidateのみ)
        for row in conn.execute(
            "SELECT id, helpful_count FROM playbook_bullets WHERE status = 'candidate'"
        ).fetchall():
            by_rederivation = _distinct_session_count(conn, row["id"]) >= PROMOTE_SESSION_COUNT
            by_track_record = row["helpful_count"] >= PROMOTE_HELPFUL_THRESHOLD
            if not (by_rederivation or by_track_record):
                continue
            conn.execute(
                "UPDATE playbook_bullets SET status = 'active' WHERE id = ?", (row["id"],)
            )
            reason = "rederivation" if by_rederivation else "track_record"
            _record_delta(conn, session_id, "promote", row["id"], {"reason": reason}, "curator")
            _set_pending_gate_status(conn, row["id"], "passed")
            summary["promoted"].append(row["id"])

        # プルーニング判定(pinnedは対象外)
        for row in conn.execute(
            """
            SELECT id, status, helpful_count, harmful_count FROM playbook_bullets
            WHERE pinned = 0 AND status IN ('candidate', 'active')
            """
        ).fetchall():
            if row["status"] == "candidate":
                should_prune = row["harmful_count"] >= CANDIDATE_PRUNE_HARMFUL
            else:
                should_prune = (
                    row["harmful_count"] >= ACTIVE_PRUNE_HARMFUL
                    and row["harmful_count"] >= row["helpful_count"]
                )
            if not should_prune:
                continue
            conn.execute(
                "UPDATE playbook_bullets SET status = 'pruned' WHERE id = ?", (row["id"],)
            )
            _record_delta(
                conn, session_id, "prune", row["id"],
                {"reason": f"harmful={row['harmful_count']} helpful={row['helpful_count']}"},
                "curator",
            )
            _set_pending_gate_status(conn, row["id"], "rejected")
            summary["pruned"].append(row["id"])
    return summary


def promote_by_human(conn, bullet_id: str, session_id: str | None = None) -> None:
    """人間による明示昇格(docs/governance.md 昇格条件3)。"""
    row = conn.execute(
        "SELECT status FROM playbook_bullets WHERE id = ?", (bullet_id,)
    ).fetchone()
    if row is None:
        raise SystemExit(f"error: ブレットが見つかりません: {bullet_id}")
    if row["status"] != "candidate":
        raise SystemExit(f"error: candidateではありません: {bullet_id} (status={row['status']})")
    with conn:
        conn.execute(
            "UPDATE playbook_bullets SET status = 'active' WHERE id = ?", (bullet_id,)
        )
        _record_delta(conn, session_id, "promote", bullet_id, {"reason": "human_review"}, "human")
        _set_pending_gate_status(conn, bullet_id, "passed")


def main() -> int:
    parser = argparse.ArgumentParser(description="評価ゲート(昇格・プルーニング)")
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--promote", metavar="BULLET_ID", help="人間による明示昇格")
    args = parser.parse_args()

    conn = connect()
    try:
        if args.promote:
            promote_by_human(conn, args.promote, args.session_id)
            print(f"promoted (human): {args.promote}")
            return 0
        summary = run_gate(conn, args.session_id)
        if summary["promoted"]:
            # 昇格時スナップショット(docs/governance.md「ロールバック」)
            from snapshot import save_snapshot

            save_snapshot(conn, "promotion")
    finally:
        conn.close()
    print(f"gate: promoted={summary['promoted']} pruned={summary['pruned']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
