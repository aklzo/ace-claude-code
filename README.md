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

## ディレクトリ構成

```
.
├── CLAUDE.md
├── docs/                    # 設計ドキュメント(上記参照)
├── db/
│   └── schema.sql           # SQLiteスキーマ(実装済み)
├── skills/playbook/
│   └── SKILL.md             # Generatorが読むプレイブック(DBからの自動コンパイル結果)
├── agents/
│   └── reflector.md         # Reflector subagent(Phase 3で実装)
├── hooks/                    # Phase 2/3で実装するフック群
├── scripts/                   # Phase 1/4/5で実装するCurator・コンパイル用スクリプト
└── .claude-plugin/
    └── plugin.json          # プラグインマニフェスト
```

## 現在の状態

`docs/roadmap.md` のPhase 0(スキーマ定義)まで完了。以降はClaude Codeで
`docs/roadmap.md` に従って実装を進める想定。
