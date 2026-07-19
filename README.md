# ace-playbook

[Agentic Context Engineering (ACE)](https://arxiv.org/abs/2510.04618) の考え方に基づき、
Claude Codeでの開発中に発生するフィードバック(テスト失敗・訂正コメント・明示的な教訓登録)から
プロジェクト固有の知見を自動的に蓄積・整理し、以降のセッションに還元する仕組み。

最終的にはClaude Codeのプラグインとしてパッケージ化し、複数のリポジトリで使い回すことを
目標としている。

## インストール

Claude Code のプラグインとして導入する。このリポジトリを clone して他プロジェクトに
組み込む使い方は想定していない(`docs/design-decisions.md` の難所3)。

```
/plugin marketplace add aklzo/ace-claude-code
/plugin install ace-playbook@ace-playbook
```

- 前提: `python3`(標準ライブラリのみ使用)と `claude` CLI(Reflectorのヘッドレス起動に使用)
- インストール後、最初のセッション開始時に `SessionStart` フックが導入先プロジェクトの
  `.claude/ace/` に DB(`playbook.db`)と空のプレイブック(`playbook.md`)を自動生成する。
  手動セットアップは不要
- 教訓の手動登録は `/note-lesson "<教訓の内容>"`(経路ごとの扱いは `docs/feedback-pipeline.md`)
- ローカルでの動作検証はGitHubを経由せず `/plugin marketplace add <このリポジトリへのローカルパス>` でも可能

## ドキュメント

実装を始める前に、必ず以下の順で読むこと。

1. [`CLAUDE.md`](./CLAUDE.md) — Claude Codeが常時読み込む中核コンテキストと非交渉の原則
2. [`docs/architecture.md`](./docs/architecture.md) — ACEの役割とClaude Code機能の対応関係
3. [`docs/data-model.md`](./docs/data-model.md) — DBスキーマとブレットのフォーマット
4. [`docs/feedback-pipeline.md`](./docs/feedback-pipeline.md) — フィードバック捕捉の配線
5. [`docs/governance.md`](./docs/governance.md) — 評価ゲート・人間による保護・ロールバック
6. [`docs/roadmap.md`](./docs/roadmap.md) — 実装はここに書かれたフェーズ順に進める

設計の「なぜ」(ACE論文との差分、却下した代替案、Claude Code適用時の技術的な難所)は
[`docs/design-decisions.md`](./docs/design-decisions.md) にまとめている。
将来構想(チーム・組織・職務レベルでのプレイブック共有)は
[`docs/team-sharing.md`](./docs/team-sharing.md) を参照(構想段階・未実装)。

## ディレクトリ構成

```
.
├── CLAUDE.md
├── docs/                    # 設計ドキュメント(上記参照)
├── db/
│   └── schema.sql           # SQLiteスキーマの正本(DB実体は利用側プロジェクトの .claude/ace/ に作られる)
├── agents/
│   └── reflector.md         # Reflectorのプロンプト正本(SessionEndフックからヘッドレス起動)
├── commands/
│   └── note-lesson.md       # /note-lesson スラッシュコマンド(人間による高信頼の教訓登録)
├── hooks/
│   ├── hooks.json           # フック登録の正本(SessionStart/PostToolUse(+Failure)/UserPromptSubmit/SessionEnd)
│   └── on-*.sh              # 各フックの薄いラッパー(処理本体は scripts/)
├── scripts/
│   ├── ace_paths.py         # パス解決とDB接続の共通モジュール
│   ├── setup_db.py          # DB初期化(冪等。SessionStartフックが初回に自動実行する)
│   ├── capture_observation.py  # テスト失敗・訂正コメントの軽量捕捉(LLM不使用)
│   ├── session_end.py       # SessionEndパイプライン(Reflector起動→Curator→ゲート→再コンパイル)
│   ├── curator_merge.py     # Curator: 決定的マージ(LLM不使用)
│   ├── governance_gate.py   # 評価ゲート(昇格・プルーニング)
│   ├── snapshot.py          # スナップショット保存・復元・セッション無効化
│   ├── compile_skill.py     # DB → playbook.md コンパイル(候補セクション・pinned警告つき)
│   └── note_lesson.py       # /note-lesson の書き込み処理
├── tests/                   # Curator・ゲート・コンパイル・スナップショットのpytest
└── .claude-plugin/
    ├── plugin.json          # プラグインマニフェスト
    └── marketplace.json     # 配布用カタログ(このリポジトリ自身を単一プラグインのマーケットプレイスにする)
```

実行時に生成されるプロジェクトごとの状態(`playbook.db`・コンパイル済み `playbook.md`)は、
プラグイン本体ではなく利用側プロジェクトの `.claude/ace/` 配下に置かれる
(`docs/data-model.md` 参照)。

実装の進捗状況は [`docs/roadmap.md`](./docs/roadmap.md) の「進捗状況」を参照。
