#!/usr/bin/env python3
"""パス解決とDB接続の共通モジュール。

プラグインのコード(このリポジトリ)と、利用側プロジェクトごとの実行時状態
(`.claude/ace/` 配下)を分離する。詳細は docs/data-model.md「DBの配置と接続時の約束」。
全スクリプトはDB接続に必ず connect() を使うこと(素の sqlite3.connect を使わない)。
"""

import os
import sqlite3
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PLUGIN_ROOT / "db" / "schema.sql"


def project_dir() -> Path:
    """利用側プロジェクトのルート。フック実行時は CLAUDE_PROJECT_DIR が設定されている。"""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(env).resolve() if env else Path.cwd()


def ace_dir() -> Path:
    return project_dir() / ".claude" / "ace"


def db_path() -> Path:
    return ace_dir() / "playbook.db"


def playbook_md_path() -> Path:
    return ace_dir() / "playbook.md"


def connect(path: Path | None = None, must_exist: bool = True) -> sqlite3.Connection:
    """接続ごとに必須のPRAGMA(foreign_keys / busy_timeout)を設定して接続を返す。

    must_exist=True の場合、DBが未初期化ならエラーにする
    (sqlite3.connect は黙って空ファイルを作ってしまうため)。
    """
    target = path if path is not None else db_path()
    if must_exist and not Path(target).exists():
        raise FileNotFoundError(
            f"DBが見つかりません: {target}\n先に `python {PLUGIN_ROOT}/scripts/setup_db.py` を実行してください。"
        )
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.row_factory = sqlite3.Row
    return conn


def next_bullet_id(conn: sqlite3.Connection) -> str:
    """b0001 形式の連番ID。呼び出し側のトランザクション内で使うこと。"""
    row = conn.execute(
        "SELECT id FROM playbook_bullets ORDER BY CAST(substr(id, 2) AS INTEGER) DESC LIMIT 1"
    ).fetchone()
    n = int(row["id"][1:]) + 1 if row else 1
    return f"b{n:04d}"
