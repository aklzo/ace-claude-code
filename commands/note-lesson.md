---
description: 教訓をプレイブックへ明示登録する(provenance=human, pinned。評価ゲートを経由しない高信頼経路)
argument-hint: "<教訓の内容>"
---

ユーザーが登録したい教訓: $ARGUMENTS

以下の手順で登録すること。

1. 教訓の内容から適切なセクション名を1つ選ぶ(既存セクションを優先。例: `testing`,
   `api-usage`, `pitfalls`, `workflow`。迷ったら `general`)
2. 次を実行して登録する(内容は一字一句変えないこと。要約・言い換えをしない。
   `CLAUDE_PLUGIN_ROOT` はプラグインとして導入された場合のみ設定されるため、
   このリポジトリ自身の開発時は `CLAUDE_PROJECT_DIR` にフォールバックする):

   ```
   python "${CLAUDE_PLUGIN_ROOT:-$CLAUDE_PROJECT_DIR}/scripts/note_lesson.py" --section <セクション> "<教訓の内容>"
   ```

3. 続けてプレイブックを再コンパイルする:

   ```
   python "${CLAUDE_PLUGIN_ROOT:-$CLAUDE_PROJECT_DIR}/scripts/compile_skill.py"
   ```

4. 登録されたブレットID・セクションをユーザーに報告する

$ARGUMENTS が空の場合は、登録したい教訓の内容をユーザーに確認すること。
