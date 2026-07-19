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

## 現在の状態

`docs/roadmap.md` の **Phase 6 まで実装済み**(テスト: `uvx pytest tests/`)。

- Phase 0: パス解決・DB初期化・コンパイラ。動作確認済み
- Phase 1: `/note-lesson`。シードブレット登録と `playbook.md` への反映を確認済み
- Phase 2: フック配線。実セッションでSessionStart注入・テスト失敗捕捉の発火を確認済み。
  **注意**: `PostToolUse` はツール成功時にしか発火しないため、exit code非0の失敗は
  `PostToolUseFailure` で捕捉する(`docs/feedback-pipeline.md`)
- Phase 3: Reflector(`scripts/session_end.py` が `claude -p` でヘッドレス起動)。
  実観測から妥当な差分JSONが得られることを確認済み
- Phase 4: Curator(`scripts/curator_merge.py`、決定的マージ)。重複判定・pin保護・
  candidate作成・delta記録をpytestで検証済み
- Phase 5: 評価ゲート(`scripts/governance_gate.py`)とコンパイル本番版
  (候補セクション・件数上限・pinned警告)。ライフサイクル統合テスト済み
- Phase 6: スナップショット(`scripts/snapshot.py`)。保存・復元・セッション無効化を検証済み

残り(Phase 7): 別リポジトリでの `/plugin install` による実地検証
(パス分離はインストール疑似再現で確認済み)。配布物(`marketplace.json`・インストール手順)は
整備済みで、上記「インストール」の手順で導入できる。
