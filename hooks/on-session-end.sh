#!/usr/bin/env bash
# SessionEnd フック: セッション1回分の観測をバッチ処理する
# (Stop フックは応答ターンごとに発火するため使わない。CLAUDE.md 非交渉の原則5)。
# 処理本体は scripts/session_end.py:
#   transcript走査([applied_bullets:]抽出)→ Reflector(claude -p)→ curator_merge → 再コンパイル
#
# 処理本体は数分かかる(claude -p)が、Claude Code は CLI 終了処理時に実行中の
# フックを強制キャンセルするため、同期実行では完走できない(Phase 7 実地検証で確認)。
# そのため stdin の JSON を読み取ったらすぐ処理本体を完全に detach し、フック自体は
# 即座に exit 0 する。進行状況と失敗は .claude/ace/logs/ に残す。
set -u
# 再帰防止: Reflector自身のヘッドレスセッションのSessionEndでは何もしない
if [ "${ACE_REFLECTOR_RUN:-}" = "1" ]; then
  exit 0
fi
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"

# ace 未初期化のプロジェクトでは何もしない(ログディレクトリも作らない)
ACE_DIR="${CLAUDE_PROJECT_DIR:-$PWD}/.claude/ace"
if [ ! -f "$ACE_DIR/playbook.db" ]; then
  exit 0
fi

# stdin の JSON(session_id / transcript_path)は detach 前にここで読み切り、
# 一時ファイル経由で処理本体へ渡す(detach 後の stdin は当てにできない)。
PAYLOAD="$(mktemp "${TMPDIR:-/tmp}/ace-session-end.XXXXXX.json")"
cat >"$PAYLOAD"

LOG_DIR="$ACE_DIR/logs"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/session-end-$(date -u +%Y%m%dT%H%M%SZ)-$$.log"

# setsid で新セッションに切り離し、親(Claude Code)の終了・SIGINT に巻き込まれないようにする。
# 一時ファイルの削除は session_end.py 側が読み取り後に行う。
nohup setsid python3 "$PLUGIN_ROOT/scripts/session_end.py" --input "$PAYLOAD" \
  </dev/null >>"$LOG_FILE" 2>&1 &
disown 2>/dev/null || true
exit 0
