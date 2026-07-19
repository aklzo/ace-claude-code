#!/usr/bin/env bash
# Phase 3 (docs/roadmap.md) で実装する。SessionEnd フックとして登録する
# (Stop フックは応答ターンごとに発火するため使わない。CLAUDE.md 非交渉の原則5)。
# 処理内容:
#   1. transcript_path のJSONLから [applied_bullets:] マーカーを抽出し観測に紐付け
#   2. そのセッションの pending_observations(未消費分)をまとめて取得
#   3. claude -p(ヘッドレス)で Reflector(agents/reflector.md)を1回起動し差分JSONを取得
#   4. scripts/curator_merge.py に引き渡す。成功時のみ観測を consumed=1 にする
echo "TODO: implement per docs/roadmap.md Phase 3" >&2
