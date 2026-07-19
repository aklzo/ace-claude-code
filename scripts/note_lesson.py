#!/usr/bin/env python3
"""人間が明示的に登録する高信頼の教訓を playbook_bullets へ直接書き込む。

/note-lesson スラッシュコマンド(commands/note-lesson.md)から呼び出される。
Reflectorのバッチ処理も評価ゲートも経由せず、provenance='human', pinned=1,
status='active' で登録する。playbook_deltas には human_note(eval_gate_status='passed')
として記録する。詳細は docs/feedback-pipeline.md「人間が明示的に登録する高信頼の教訓」。
"""

import argparse
import json
import sys
import uuid

from ace_paths import connect, next_bullet_id


def main() -> int:
    parser = argparse.ArgumentParser(description="人間による教訓の明示登録")
    parser.add_argument("content", help="教訓の内容")
    parser.add_argument("--section", default="general", help="プレイブック内の分類(例: testing, pitfalls)")
    parser.add_argument("--session-id", default=None, help="登録元セッションID(任意)")
    args = parser.parse_args()

    content = args.content.strip()
    if not content:
        print("error: 教訓の内容が空です", file=sys.stderr)
        return 1

    conn = connect()
    try:
        with conn:
            bullet_id = next_bullet_id(conn)
            conn.execute(
                """
                INSERT INTO playbook_bullets (id, section, content, status, provenance, pinned)
                VALUES (?, ?, ?, 'active', 'human', 1)
                """,
                (bullet_id, args.section, content),
            )
            payload = json.dumps(
                {"section": args.section, "content": content}, ensure_ascii=False
            )
            conn.execute(
                """
                INSERT INTO playbook_deltas
                    (delta_id, session_id, operation_type, target_bullet_id,
                     payload, source, applied, eval_gate_status)
                VALUES (?, ?, 'human_note', ?, ?, 'human', 1, 'passed')
                """,
                (f"d{uuid.uuid4().hex[:12]}", args.session_id, bullet_id, payload),
            )
    finally:
        conn.close()

    print(f"registered: {bullet_id} [{args.section}] {content}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
