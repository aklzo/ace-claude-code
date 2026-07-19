import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from ace_paths import SCHEMA_PATH, connect  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    """schema.sql から初期化した一時DBへの接続。"""
    db = tmp_path / "playbook.db"
    c = connect(db, must_exist=False)
    c.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    c.commit()
    yield c
    c.close()
