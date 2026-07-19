#!/usr/bin/env python3
"""利用側プロジェクトの .claude/ace/playbook.db を db/schema.sql から初期化する。

冪等(スキーマは CREATE IF NOT EXISTS のみ)なので、既存DBに対して実行しても安全。
接続時の約束(PRAGMA)は docs/data-model.md を参照。
"""

import sys

from ace_paths import SCHEMA_PATH, ace_dir, connect, db_path


def main() -> int:
    ace_dir().mkdir(parents=True, exist_ok=True)
    conn = connect(db_path(), must_exist=False)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    print(f"initialized: {db_path()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
