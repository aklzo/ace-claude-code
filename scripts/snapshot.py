#!/usr/bin/env python3
"""スナップショットとロールバック(docs/governance.md「ロールバック」)。

- 保存: playbook_bullets 全体をJSONとして playbook_snapshots に保存する
  (daily: SessionEndパイプラインが1日1回 / promotion: 昇格発生時 / manual: 人間の明示操作)
- 復元: 指定スナップショット時点の状態へ戻す。物理削除はせず(非交渉の原則4)、
  スナップショットに存在するブレットはフィールドを巻き戻し、スナップショット以後に
  作られたブレットは status='pruned' のソフトデリートにする。
  pinnedの人間ブレット(provenance='human', pinned=1)は復元処理でも変更しない
  (非交渉の原則2。警告を出して人間の判断に委ねる)
- セッション無効化: 特定セッション由来のdeltaを決定的な逆操作で打ち消す
  (そのセッションのFBが信頼できないと判明した場合の運用。docs/governance.md)
"""

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone

from ace_paths import connect

BULLET_FIELDS = (
    "id", "section", "content", "helpful_count", "harmful_count",
    "status", "provenance", "pinned", "created_at",
)


def save_snapshot(conn, reason: str) -> str:
    rows = conn.execute(
        f"SELECT {', '.join(BULLET_FIELDS)} FROM playbook_bullets ORDER BY id"
    ).fetchall()
    snapshot_id = f"snap{uuid.uuid4().hex[:12]}"
    content = json.dumps([dict(r) for r in rows], ensure_ascii=False)
    with conn:
        conn.execute(
            "INSERT INTO playbook_snapshots (snapshot_id, reason, content) VALUES (?, ?, ?)",
            (snapshot_id, reason, content),
        )
    return snapshot_id


def maybe_daily_snapshot(conn) -> str | None:
    """当日(UTC)のdailyスナップショットが未保存なら保存する。"""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    row = conn.execute(
        "SELECT 1 FROM playbook_snapshots WHERE reason = 'daily' AND date(timestamp) = ? LIMIT 1",
        (today,),
    ).fetchone()
    if row:
        return None
    return save_snapshot(conn, "daily")


def _record_prune_delta(conn, bullet_id, reason, source="human"):
    conn.execute(
        """
        INSERT INTO playbook_deltas
            (delta_id, session_id, operation_type, target_bullet_id,
             payload, source, applied, eval_gate_status)
        VALUES (?, NULL, 'prune', ?, ?, ?, 1, 'passed')
        """,
        (f"d{uuid.uuid4().hex[:12]}", bullet_id, json.dumps({"reason": reason}, ensure_ascii=False), source),
    )


def restore_snapshot(conn, snapshot_id: str) -> dict:
    """スナップショット時点の状態へ復元する。

    復元前に現在状態を manual スナップショットとして自動保存する(監査と再復元のため)。
    """
    row = conn.execute(
        "SELECT content FROM playbook_snapshots WHERE snapshot_id = ?", (snapshot_id,)
    ).fetchone()
    if row is None:
        raise SystemExit(f"error: スナップショットが見つかりません: {snapshot_id}")
    snapshot_bullets = {b["id"]: b for b in json.loads(row["content"])}

    backup_id = save_snapshot(conn, "manual")
    summary = {"backup_snapshot_id": backup_id, "reverted": [], "pruned": [], "skipped_pinned": []}

    with conn:
        current = {
            r["id"]: r
            for r in conn.execute(f"SELECT {', '.join(BULLET_FIELDS)} FROM playbook_bullets").fetchall()
        }
        for bullet_id, cur in current.items():
            if cur["provenance"] == "human" and cur["pinned"] == 1:
                snap = snapshot_bullets.get(bullet_id)
                if snap is None or dict(cur) != snap:
                    summary["skipped_pinned"].append(bullet_id)
                continue
            snap = snapshot_bullets.get(bullet_id)
            if snap is None:
                # スナップショット以後に作られたブレット: ソフトデリート
                if cur["status"] != "pruned":
                    conn.execute(
                        "UPDATE playbook_bullets SET status = 'pruned' WHERE id = ?", (bullet_id,)
                    )
                    _record_prune_delta(conn, bullet_id, f"restore to {snapshot_id}")
                    summary["pruned"].append(bullet_id)
            elif any(dict(cur)[k] != snap[k] for k in BULLET_FIELDS if k != "created_at"):
                conn.execute(
                    """
                    UPDATE playbook_bullets
                    SET section = ?, content = ?, helpful_count = ?, harmful_count = ?,
                        status = ?, provenance = ?, pinned = ?
                    WHERE id = ?
                    """,
                    (
                        snap["section"], snap["content"], snap["helpful_count"],
                        snap["harmful_count"], snap["status"], snap["provenance"],
                        snap["pinned"], bullet_id,
                    ),
                )
                summary["reverted"].append(bullet_id)
        # スナップショットにあり現在存在しないIDは物理削除された場合のみで、
        # 本システムは物理削除しないため通常発生しない(発生時は手動対応)
    return summary


def invalidate_session(conn, session_id: str) -> dict:
    """特定セッション由来の適用済みdeltaを逆操作で打ち消し、rejectedにする。

    逆操作の対応:
      add         → 作成されたブレットを pruned に(curator作成分のみ)
      dedup_merge → 吸収先の helpful_count を-1
      update_counter → payloadのtypeに応じてカウンターを-1
      promote     → candidate に戻す
      human_note / prune → 自動では戻さない(pinned保護・状態不明のため警告のみ)
    """
    deltas = conn.execute(
        """
        SELECT delta_id, operation_type, target_bullet_id, payload
        FROM playbook_deltas
        WHERE session_id = ? AND applied = 1 AND eval_gate_status != 'rejected'
        ORDER BY timestamp
        """,
        (session_id,),
    ).fetchall()
    summary = {"undone": [], "warnings": []}
    with conn:
        for d in deltas:
            op, target = d["operation_type"], d["target_bullet_id"]
            payload = json.loads(d["payload"]) if d["payload"] else {}
            if op == "add":
                conn.execute(
                    """
                    UPDATE playbook_bullets SET status = 'pruned'
                    WHERE id = ? AND provenance = 'curator'
                    """,
                    (target,),
                )
            elif op == "dedup_merge":
                conn.execute(
                    "UPDATE playbook_bullets SET helpful_count = MAX(helpful_count - 1, 0) WHERE id = ?",
                    (target,),
                )
            elif op == "update_counter":
                column = (
                    "helpful_count"
                    if payload.get("type") == "mark_helpful"
                    else "harmful_count"
                )
                conn.execute(
                    f"UPDATE playbook_bullets SET {column} = MAX({column} - 1, 0) WHERE id = ?",
                    (target,),
                )
            elif op == "promote":
                conn.execute(
                    "UPDATE playbook_bullets SET status = 'candidate' WHERE id = ? AND status = 'active'",
                    (target,),
                )
            else:  # human_note / prune
                summary["warnings"].append(f"{d['delta_id']} ({op}) は自動では戻せません")
                continue
            conn.execute(
                "UPDATE playbook_deltas SET eval_gate_status = 'rejected' WHERE delta_id = ?",
                (d["delta_id"],),
            )
            summary["undone"].append(d["delta_id"])
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="スナップショットとロールバック")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--save", choices=["daily", "promotion", "manual"])
    group.add_argument("--restore", metavar="SNAPSHOT_ID")
    group.add_argument("--invalidate-session", metavar="SESSION_ID")
    group.add_argument("--list", action="store_true")
    args = parser.parse_args()

    conn = connect()
    try:
        if args.save:
            print(f"saved: {save_snapshot(conn, args.save)} ({args.save})")
        elif args.restore:
            summary = restore_snapshot(conn, args.restore)
            print(
                f"restored to {args.restore}: reverted={summary['reverted']} "
                f"pruned={summary['pruned']} (backup: {summary['backup_snapshot_id']})"
            )
            for b in summary["skipped_pinned"]:
                print(f"warning: pinnedブレット {b} は復元対象外です(人間が確認してください)", file=sys.stderr)
        elif args.invalidate_session:
            summary = invalidate_session(conn, args.invalidate_session)
            print(f"invalidated: {summary['undone']}")
            for w in summary["warnings"]:
                print(f"warning: {w}", file=sys.stderr)
        else:
            for r in conn.execute(
                "SELECT snapshot_id, timestamp, reason FROM playbook_snapshots ORDER BY timestamp DESC"
            ):
                print(f"{r['snapshot_id']}  {r['timestamp']}  {r['reason']}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
