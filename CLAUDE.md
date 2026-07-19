# CLAUDE.md

このファイルはClaude Codeが毎セッション読み込む、プロジェクトの中核コンテキストです。
詳細設計は `docs/` 配下を参照してください。実装中に判断に迷ったら、まずこのファイルの
「非交渉の原則」に立ち返ってください。

## プロジェクトの目的

本リポジトリは、[Agentic Context Engineering (ACE)](https://arxiv.org/abs/2510.04618) の
考え方に基づき、開発中に発生するフィードバック(テスト失敗・人間の訂正コメントなど)から
プロジェクト固有の知見(プレイブック)を自動的に蓄積・整理し、Claude Codeの以降のセッションに
還元する仕組みを実装するものです。

このリポジトリ自体が最終的に **Claude Codeのプラグイン** としてパッケージ化され、他のリポジトリでも
使い回せることをゴールとします。

## アーキテクチャの要約

ACEの3つの役割を、Claude Codeの機能に以下のようにマッピングします。詳細は `docs/architecture.md`。

| ACEの役割 | 実装 |
|---|---|
| Generator | メインセッション。プレイブックは`SessionStart`フックで注入されるコンパイル済み `.claude/ace/playbook.md` として読み込む |
| Reflector | プロンプト正本は `agents/reflector.md`。`SessionEnd`フックから `claude -p`(ヘッドレス)でバッチ起動 |
| Curator | 非LLMの決定的マージロジック(`scripts/curator_merge.py`)。フックから呼び出す |
| プレイブック本体 | SQLite。スキーマ正本は `db/schema.sql`、DB実体は利用側プロジェクトの `.claude/ace/playbook.db`。playbook.mdはそこからのコンパイル結果 |

## 非交渉の原則(実装時に絶対に外してはいけない制約)

1. **Curatorのマージ処理はLLMを使わない、決定的なロジックで実装すること。**
   判断(何が良かった/悪かったか)はReflectorが行い、書き込み(DBへの反映)はルールベースで行う。
   この分離を崩すと、ACEが防ごうとしているcontext collapse(反復的な要約による情報劣化)が再発する。
2. **人間が明示的に登録したブレット(`provenance='human'`, `pinned=1`)の内容と存在を、
   自動処理が変更してはならない。** 内容の書き換え・自動プルーニング・重複統合で消される側に
   なることを常に禁止する。ただしhelpful/harmfulカウンターの更新は記録してよい(人間が自分の
   ルールの有効性を観察できるようにするため)。詳細は `docs/data-model.md` の「pinnedの意味」。
3. **Reflector/Curatorが生成した差分は、本番セクションへ直接反映せず、必ず「候補(candidate)」
   として明示された段階を経由すること。** 候補から本番への昇格条件は `docs/governance.md`。
4. **全ての差分操作(delta)は追記専用のログとして保存し、物理削除しないこと。**
   ロールバックと監査のために、`status`列によるソフトデリートを用いる。
5. **Reflectorの起動単位は1セッション(1バッチ)を基本とすること。**
   個々のツール呼び出しごとにLLMコールを発生させない(コスト・ノイズの両面で問題になる)。
   起動トリガーは`SessionEnd`フックを用いる(`Stop`フックは応答ターンごとに発火するため使わない)。

## 実装の進め方

`docs/roadmap.md` に沿って、フェーズごとに実装してください。各フェーズの完了条件も
そこに記載しています。フェーズを飛ばしたり、複数フェーズを並行で始めないこと
(前段の設計が固まる前に後段を作ると手戻りが大きくなるため)。

## ドキュメント一覧

- `docs/architecture.md` — ACEの役割とClaude Code機能の対応関係、設計の背景
- `docs/data-model.md` — DBスキーマ、ブレットのフォーマット、provenance/pinの意味
- `docs/feedback-pipeline.md` — フィードバックの捕捉経路(テスト失敗・人間コメント・明示的な教訓登録)
- `docs/governance.md` — 評価ゲート、カナリア昇格、人間によるpin、ロールバック
- `docs/roadmap.md` — フェーズごとの実装手順(実装時はここから読み始める)
- `docs/design-decisions.md` — 設計判断の記録(論文との差分・却下した代替案・Claude Code適用の難所)
