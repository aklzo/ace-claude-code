#!/usr/bin/env python3
"""DBの現在状態から .claude/ace/playbook.md をコンパイルする(本番版)。

構成(docs/architecture.md「プレイブック本体」、docs/governance.md「候補セクション」):
  1. status='active' のブレット: セクションごとに helpful_count - harmful_count の高い順
  2. status='candidate' のブレット: 明示ラベル付きの「候補(試験運用中)」セクション。
     件数上限(10件)を超えた分は helpful_count - harmful_count の高い順で切り捨てる
  3. pinnedブレットの harmful_count 蓄積(2以上)の警告レポート: 人間の判断を仰ぐため
     playbook.md に含め、stdoutにも出力する
"""

import sqlite3
import sys

from ace_paths import connect, playbook_md_path

CANDIDATE_LIMIT = 10  # 候補セクションの件数上限(docs/governance.md)
PINNED_WARNING_HARMFUL = 2  # pinned警告の閾値(docs/governance.md「自動プルーニングの規則」)

HEADER = """\
# プロジェクトプレイブック

このファイルは `.claude/ace/playbook.db` から `scripts/compile_skill.py` により自動生成される。
**直接編集しないこと。** 知見の追加は `/note-lesson` コマンドを使うこと。

## 運用ルール(Generatorへの指示)

このプレイブックのいずれかのブレットを適用してタスクを進めた場合、作業ログの末尾に
以下の形式で参照したブレットIDを記録すること。該当がなければ何も記載しなくてよい。

```
[applied_bullets: b0012, b0042]
```
"""

CANDIDATE_HEADER = """\

## 候補(試験運用中)

以下は**検証中の知見**であり、まだ本番昇格していない。適用する場合は上記の
`[applied_bullets:]` 記録に加え、役に立った/誤誘導だったと判断した場合はその旨を
作業ログに明記すること(昇格・プルーニング判定の材料になる)。
"""


def _format_bullet(row) -> str:
    pin = " [pinned]" if row["pinned"] else ""
    return f"- `{row['id']}`{pin} {row['content']}"


def compile_playbook(conn: sqlite3.Connection) -> tuple[str, list[str]]:
    """playbook.md の本文と、pinned警告メッセージのリストを返す。"""
    active = conn.execute(
        """
        SELECT id, section, content, helpful_count, harmful_count, pinned
        FROM playbook_bullets
        WHERE status = 'active'
        ORDER BY section, (helpful_count - harmful_count) DESC, id
        """
    ).fetchall()
    parts = [HEADER]
    current_section = None
    for row in active:
        if row["section"] != current_section:
            current_section = row["section"]
            parts.append(f"\n## {current_section}\n")
        parts.append(_format_bullet(row))
    if not active:
        parts.append("\n(まだ本番のブレットは登録されていない)")

    candidates = conn.execute(
        """
        SELECT id, section, content, helpful_count, harmful_count, pinned
        FROM playbook_bullets
        WHERE status = 'candidate'
        ORDER BY (helpful_count - harmful_count) DESC, id
        LIMIT ?
        """,
        (CANDIDATE_LIMIT,),
    ).fetchall()
    if candidates:
        parts.append(CANDIDATE_HEADER)
        for row in candidates:
            parts.append(f"- `{row['id']}` [{row['section']}] {row['content']}")

    warnings = [
        f"pinnedブレット {row['id']} に harmful_count={row['harmful_count']} が蓄積しています"
        f"(helpful={row['helpful_count']})。内容の見直しを検討してください: {row['content']}"
        for row in conn.execute(
            """
            SELECT id, content, helpful_count, harmful_count FROM playbook_bullets
            WHERE pinned = 1 AND harmful_count >= ?
            ORDER BY harmful_count DESC, id
            """,
            (PINNED_WARNING_HARMFUL,),
        ).fetchall()
    ]
    if warnings:
        parts.append("\n## ⚠ pinnedブレットへの警告(人間の確認が必要)\n")
        parts.extend(f"- {w}" for w in warnings)

    return "\n".join(parts) + "\n", warnings


def main() -> int:
    conn = connect()
    try:
        output, warnings = compile_playbook(conn)
    finally:
        conn.close()
    playbook_md_path().write_text(output, encoding="utf-8")
    print(f"compiled: {playbook_md_path()}")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
