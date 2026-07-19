#!/usr/bin/env python3
"""Curator: Reflectorが出力したJSON操作を決定的なロジックでDBへ反映する。

LLMは一切使用しない(CLAUDE.md 非交渉の原則1)。判断はReflector、書き込みは本スクリプト。

操作語彙(docs/data-model.md「Reflector出力とdelta操作の対応」):
  - add: 重複判定(閾値・正規化ルールは docs/data-model.md「重複判定」が正本)
      - 重複あり → 吸収先の helpful_count を+1、delta は dedup_merge(pinnedも吸収先になれる。内容不変)
      - 重複なし → status='candidate' で新規追加、delta は add
  - mark_helpful / mark_harmful: 対象ブレットのカウンターを増分、delta は update_counter
  - pinned=1 のブレットの内容・存在は一切変更しない(カウンター更新のみ可。非交渉の原則2)
  - 全deltaを playbook_deltas へ追記。Reflector提案由来は eval_gate_status='pending'
    (candidate→activeの昇格は Phase 5 のゲートが行う。非交渉の原則3)

不正な操作(未知のtype・実在しないtarget)はエラーにせず警告してスキップする
(Reflectorの出力は信頼しきらない)。
"""

import argparse
import difflib
import json
import re
import sys
import unicodedata
import uuid

from ace_paths import connect, next_bullet_id

SIMILARITY_THRESHOLD = 0.8
_PUNCT_RE = re.compile(r"[。、,.!?:;()()\[\]「」'\"`‘’“”]")
_WS_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """重複判定用の正規化(docs/data-model.md「重複判定」)。"""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _WS_RE.sub("", text)
    return _PUNCT_RE.sub("", text)


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def find_duplicate(conn, content: str):
    """status != 'pruned' の全ブレットから最類似の重複を探す。無ければNone。

    同率の場合はIDの小さい(古い)方を吸収先にする。
    """
    best_row, best_ratio = None, 0.0
    rows = conn.execute(
        "SELECT id, content, pinned FROM playbook_bullets WHERE status != 'pruned' ORDER BY id"
    ).fetchall()
    for row in rows:
        ratio = similarity(content, row["content"])
        if ratio > best_ratio:
            best_row, best_ratio = row, ratio
    if best_row is not None and best_ratio >= SIMILARITY_THRESHOLD:
        return best_row
    return None


def _record_delta(conn, session_id, operation_type, target_bullet_id, payload, *,
                  source="reflector", eval_gate_status="pending"):
    conn.execute(
        """
        INSERT INTO playbook_deltas
            (delta_id, session_id, operation_type, target_bullet_id,
             payload, source, applied, eval_gate_status)
        VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            f"d{uuid.uuid4().hex[:12]}",
            session_id,
            operation_type,
            target_bullet_id,
            json.dumps(payload, ensure_ascii=False),
            source,
            eval_gate_status,
        ),
    )


def apply_operations(conn, session_id: str, operations: list[dict]) -> dict:
    """操作リストを1トランザクションで適用し、適用結果の要約を返す。"""
    summary = {"added": [], "deduped": [], "counted": [], "skipped": []}
    with conn:
        for op in operations:
            op_type = op.get("type")
            if op_type == "add":
                content = (op.get("content") or "").strip()
                if not content:
                    summary["skipped"].append((op, "contentが空"))
                    continue
                dup = find_duplicate(conn, content)
                if dup is not None:
                    # 吸収(独立した再導出は支持の証拠)。pinnedでも内容は変更しない
                    conn.execute(
                        "UPDATE playbook_bullets SET helpful_count = helpful_count + 1 WHERE id = ?",
                        (dup["id"],),
                    )
                    _record_delta(conn, session_id, "dedup_merge", dup["id"], op)
                    summary["deduped"].append(dup["id"])
                else:
                    bullet_id = next_bullet_id(conn)
                    conn.execute(
                        """
                        INSERT INTO playbook_bullets
                            (id, section, content, status, provenance, pinned)
                        VALUES (?, ?, ?, 'candidate', 'curator', 0)
                        """,
                        (bullet_id, op.get("section") or "general", content),
                    )
                    _record_delta(conn, session_id, "add", bullet_id, op)
                    summary["added"].append(bullet_id)
            elif op_type in ("mark_helpful", "mark_harmful"):
                target = op.get("target_bullet_id")
                row = conn.execute(
                    "SELECT id FROM playbook_bullets WHERE id = ?", (target,)
                ).fetchone()
                if row is None:
                    summary["skipped"].append((op, f"target不明: {target}"))
                    continue
                column = "helpful_count" if op_type == "mark_helpful" else "harmful_count"
                conn.execute(
                    f"UPDATE playbook_bullets SET {column} = {column} + 1 WHERE id = ?",
                    (target,),
                )
                _record_delta(conn, session_id, "update_counter", target, op)
                summary["counted"].append(target)
            else:
                summary["skipped"].append((op, f"未知のtype: {op_type}"))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Reflector差分JSONの決定的マージ")
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--input", help="差分JSONファイル(省略時はstdin)")
    args = parser.parse_args()

    if args.input:
        with open(args.input, encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = json.load(sys.stdin)
    operations = data.get("operations")
    if not isinstance(operations, list):
        print("error: operations配列がありません", file=sys.stderr)
        return 1

    conn = connect()
    try:
        summary = apply_operations(conn, args.session_id, operations)
    finally:
        conn.close()

    for op, reason in summary["skipped"]:
        print(f"skipped ({reason}): {json.dumps(op, ensure_ascii=False)}", file=sys.stderr)
    print(
        f"curator_merge: added={summary['added']} deduped={summary['deduped']} "
        f"counted={summary['counted']} skipped={len(summary['skipped'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
