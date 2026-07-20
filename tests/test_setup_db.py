"""setup_db の初期化テスト(.gitignore 生成と冪等性)。"""

import setup_db


def run_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert setup_db.main() == 0
    return tmp_path / ".claude" / "ace"


class TestSetupDb:
    def test_creates_db_and_gitignore(self, monkeypatch, tmp_path):
        ace = run_setup(monkeypatch, tmp_path)
        assert (ace / "playbook.db").exists()
        assert (ace / ".gitignore").read_text(encoding="utf-8") == "*\n"

    def test_existing_gitignore_is_not_overwritten(self, monkeypatch, tmp_path):
        ace = tmp_path / ".claude" / "ace"
        ace.mkdir(parents=True)
        (ace / ".gitignore").write_text("playbook.db\n", encoding="utf-8")
        run_setup(monkeypatch, tmp_path)
        assert (ace / ".gitignore").read_text(encoding="utf-8") == "playbook.db\n"

    def test_idempotent_on_existing_db(self, monkeypatch, tmp_path):
        run_setup(monkeypatch, tmp_path)
        run_setup(monkeypatch, tmp_path)  # 2回目もエラーにならない
