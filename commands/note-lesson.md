---
description: 教訓をプレイブックへ明示登録する(provenance=human, pinned。評価ゲートを経由しない高信頼経路)
argument-hint: "<教訓の内容>"
---

ユーザーが登録したい教訓: $ARGUMENTS

以下の手順で登録すること。

1. 教訓の内容から適切なセクション名を1つ選ぶ(既存セクションを優先。例: `testing`,
   `api-usage`, `pitfalls`, `workflow`。迷ったら `general`)
2. 次を**1回のBashコマンドとして一括実行**する(登録→再コンパイルまで。教訓の内容は
   一字一句変えないこと。要約・言い換えをしない)。`CLAUDE_PLUGIN_ROOT` /
   `CLAUDE_PROJECT_DIR` はフックと違いBashツールの環境には伝播しないことがあるため、
   プラグインキャッシュ→カレントディレクトリの順でフォールバックする。`python` コマンドが
   存在しない環境があるため必ず `python3` を使う:

   ```bash
   ACE_ROOT="${CLAUDE_PLUGIN_ROOT:-}"
   if [ ! -f "$ACE_ROOT/scripts/note_lesson.py" ]; then
     ACE_ROOT="$(ls -d "$HOME"/.claude/plugins/cache/ace-playbook/ace-playbook/* 2>/dev/null | sort -V | tail -1)"
   fi
   if [ ! -f "$ACE_ROOT/scripts/note_lesson.py" ]; then
     ACE_ROOT="${CLAUDE_PROJECT_DIR:-$PWD}"  # このリポジトリ自身の開発時
   fi
   python3 "$ACE_ROOT/scripts/note_lesson.py" --section <セクション> "<教訓の内容>" \
     && python3 "$ACE_ROOT/scripts/compile_skill.py"
   ```

3. 登録されたブレットID・セクションをユーザーに報告する

$ARGUMENTS が空の場合は、登録したい教訓の内容をユーザーに確認すること。
