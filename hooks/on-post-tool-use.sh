#!/usr/bin/env bash
# PostToolUse / PostToolUseFailure フック(matcher: Bash): テスト/ビルドコマンドの
# 失敗を検知し pending_observations へ記録する。PostToolUseは成功時にしか発火しない
# ため、exit code非0の失敗は PostToolUseFailure で拾う(両イベントを本スクリプトに配線)。
# 判定ロジックは scripts/capture_observation.py(LLM不使用。docs/feedback-pipeline.md 参照)。
set -u
PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
exec python3 "$PLUGIN_ROOT/scripts/capture_observation.py" --source post_tool_use
