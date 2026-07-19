#!/usr/bin/env bash
# SessionStart フック: コンパイル済みプレイブック(.claude/ace/playbook.md)を
# セッションの追加コンテキストとして注入する(docs/architecture.md「プレイブック本体」)。
# スキル(description駆動)経由の配信は読み込み保証がないため、この注入が正式な配信経路。
set -u
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PLAYBOOK="${CLAUDE_PROJECT_DIR:-.}/.claude/ace/playbook.md"
# 初回は自動セットアップ(setup_dbは冪等。プラグイン導入直後のプロジェクトを想定)
if [ ! -f "$PLAYBOOK" ]; then
  python3 "$PLUGIN_ROOT/scripts/setup_db.py" >&2 || exit 0
  python3 "$PLUGIN_ROOT/scripts/compile_skill.py" >&2 || exit 0
fi
[ -f "$PLAYBOOK" ] || exit 0
python3 - "$PLAYBOOK" <<'PY'
import json, sys
content = open(sys.argv[1], encoding="utf-8").read()
print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": content,
    }
}, ensure_ascii=False))
PY
exit 0
