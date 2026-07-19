#!/usr/bin/env bash
# SessionEnd フック: セッション1回分の観測をバッチ処理する
# (Stop フックは応答ターンごとに発火するため使わない。CLAUDE.md 非交渉の原則5)。
# 処理本体は scripts/session_end.py:
#   transcript走査([applied_bullets:]抽出)→ Reflector(claude -p)→ curator_merge → 再コンパイル
set -u
# 再帰防止: Reflector自身のヘッドレスセッションのSessionEndでは何もしない
if [ "${ACE_REFLECTOR_RUN:-}" = "1" ]; then
  exit 0
fi
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
exec python3 "$PLUGIN_ROOT/scripts/session_end.py"
