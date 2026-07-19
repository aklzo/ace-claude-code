# 実装ロードマップ

実装はここに書かれたフェーズの順序で進めること。各フェーズの完了条件を満たしてから
次のフェーズに着手する。フェーズを飛ばさないこと(特にPhase 2を飛ばしてPhase 3から
始めると、Reflectorに渡すFBの質が担保できない)。

## Phase 0: スキーマとリポジトリ基盤

- `db/schema.sql` を実際のSQLiteファイルとして初期化するセットアップスクリプトを作成する
- `.claude-plugin/plugin.json` を実プラグインとして最低限動作する内容に仕上げる
- **完了条件**: `sqlite3 db/playbook.db < db/schema.sql` でDBが初期化でき、空のプレイブックが
  `skills/playbook/SKILL.md` としてコンパイルされる(中身は空でよい)

## Phase 1: 人間によるシードの登録

- `scripts/note_lesson.py` を実装する(`docs/feedback-pipeline.md` の仕様通り)
- `/note-lesson` スラッシュコマンドとして登録する
- 数件、手動でこのリポジトリ自身の既知の注意点をシードとして登録してみる
- **完了条件**: 人間が登録したブレットが `provenance='human'`, `pinned=true` でDBに入り、
  `scripts/compile_skill.py` で `SKILL.md` に反映されることを確認する

## Phase 2: フィードバック捕捉(FB源の配線)

- `hooks/on-post-tool-use.sh`: テスト/ビルドコマンドの失敗を検知し `pending_observations` へ
- `hooks/on-user-prompt-submit.sh`: 軽量なキーワード判定でユーザーの訂正コメントを検知し
  `pending_observations` へ
- Generator側の指示として、`skills/playbook/SKILL.md` に「適用したブレットIDを記録する」
  旨の指示文を追加する(`docs/feedback-pipeline.md` の「ブレット使用ログ」参照)
- **完了条件**: 意図的にテストを失敗させたセッション、および意図的に訂正コメントを送った
  セッションの両方で、`pending_observations` にレコードが積まれることを確認する。
  この段階ではまだReflectorは呼ばない

## Phase 3: Reflector

- `agents/reflector.md` を実装する。入力は `pending_observations`(該当セッション分)と、
  参照されたブレットの内容。出力は `docs/architecture.md` に示した形式のJSON
- `hooks/on-stop.sh` から、そのセッションの `pending_observations` をまとめてReflectorへ渡す
- **完了条件**: 意図的に失敗するテストを含むセッションを実行し、セッション終了時に
  妥当な差分JSON(operations)が出力されることを確認する

## Phase 4: Curator(決定的マージ)

- `scripts/curator_merge.py` を実装する。LLMを使わないこと(`CLAUDE.md`の非交渉の原則を参照)
  - 埋め込みによる重複判定 → 閾値超えなら既存ブレットのカウンター更新
  - 新規ブレットは `playbook_bullets` に追加、`playbook_deltas` にも記録
  - `pinned=true` のブレットは一切変更しない
  - 反映は即座に行わず `eval_gate_status='pending'` のままにする
- **完了条件**: Phase 3で得た差分JSONを実際にDBへ反映し、`playbook_deltas` に履歴が残ることを
  確認する。この時点では `SKILL.md` はまだ更新されない(ゲート未通過のため)

## Phase 5: 評価ゲートとコンパイル

- `docs/governance.md` の評価ゲートを実装する。最初は単純なルール
  (「helpful_countが一定回数に達したら昇格」など)でよい
- `scripts/compile_skill.py` を、ゲート通過分のみを対象に拡張する
- **完了条件**: 複数回の疑似セッションを回し、ゲートを通過したブレットだけが
  `SKILL.md` に反映されることを確認する

## Phase 6: スナップショットとロールバック

- `playbook_snapshots` への定期保存(日次、または昇格タイミング)を実装する
- 特定スナップショットへの復元、特定 `session_id` のdelta無効化の運用手順を
  `docs/governance.md` に追記する形で整備する
- **完了条件**: スナップショットからの復元が実際に動作することを確認する

## Phase 7: プラグイン化と配布

- ここまでの `skills/`, `agents/`, `hooks/` を `.claude-plugin/plugin.json` を正本として
  1つのプラグインにまとめる
- 別リポジトリで `/plugin install` して動作することを確認する
- 必要であれば `marketplace.json` を用意し、社内配布用のマーケットプレイスとして公開する

## 実装時の注意

- 各フェーズの完了条件は、次フェーズに進む前に必ず自分(Claude Code自身)で動作確認すること
- 疑わしい場合は `CLAUDE.md` の「非交渉の原則」を優先する。速度よりも設計の一貫性を優先すること
- 実装が仕様と乖離する場合(例: 埋め込みモデルの選定、閾値の具体的な値など、本ドキュメント群が
  明記していない実装詳細)は、対応する `docs/*.md` に追記してから実装に進むこと
