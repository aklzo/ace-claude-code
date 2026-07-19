#!/usr/bin/env bash
# UserPromptSubmit フック: 訂正コメントらしき発言を軽量なキーワード判定で検知し
# pending_observations へ記録する。誤検知は許容(取りこぼしの方が損失が大きい)。
# 判定ロジックは scripts/capture_observation.py(docs/feedback-pipeline.md 参照)。
set -u
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
exec python3 "$PLUGIN_ROOT/scripts/capture_observation.py" --source user_prompt_submit
