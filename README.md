# ace-playbook

[Agentic Context Engineering (ACE)](https://arxiv.org/abs/2510.04618) の考え方に基づき、
Claude Codeでの開発中に発生するフィードバック(テスト失敗・訂正コメント・明示的な教訓登録)から
プロジェクト固有の知見を自動的に蓄積・整理し、以降のセッションに還元する仕組み。

最終的にはClaude Codeのプラグインとしてパッケージ化し、複数のリポジトリで使い回すことを
目標としている。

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
│   └── reflector.md         # Reflectorのプロンプト正本(SessionEndフックからヘッドレス起動。Phase 3)
├── hooks/                   # SessionStart注入・FB捕捉・SessionEnd起動のフック群(Phase 2/3で実装)
├── scripts/                 # セットアップ・Curator・コンパイル用スクリプト(Phase 0/1/4/5で実装)
└── .claude-plugin/
    └── plugin.json          # プラグインマニフェスト
```

実行時に生成されるプロジェクトごとの状態(`playbook.db`・コンパイル済み `playbook.md`)は、
プラグイン本体ではなく利用側プロジェクトの `.claude/ace/` 配下に置かれる
(`docs/data-model.md` 参照)。

## 現在の状態

`docs/roadmap.md` のPhase 0のうちスキーマ定義と設計ドキュメントの改訂まで完了
(SessionEnd起動・候補セクション方式・プロジェクトごとのパス解決を反映済み)。
以降はClaude Codeで `docs/roadmap.md` に従って実装を進める想定。
