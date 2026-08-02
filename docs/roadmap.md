# 実装ロードマップ

## 進捗状況

**Phase 7 まで完了**(テスト: `uvx pytest tests/`)。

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

- Phase 7: 別リポジトリでの `/plugin install` による実地検証。実運用フローの一巡
  (注入→捕捉→Reflector→還元)と、検証で見つかった不具合の修正(v0.1.1 detach、
  v0.1.2 /note-lesson・gitignore)まで完了。v0.1.2 の実地再検証とループ最終区間の
  集計確認も実施済み(残るは検証台の削除のみ)。記録は
  `docs/verification-phase7.md` を参照

## 進め方

実装はここに書かれたフェーズの順序で進めること。各フェーズの完了条件を満たしてから
次のフェーズに着手する。フェーズを飛ばさないこと(特にPhase 2を飛ばしてPhase 3から
始めると、Reflectorに渡すFBの質が担保できない)。

## Phase 0: パス解決・スキーマ・リポジトリ基盤

プラグイン配布を見据え、「プラグインのコード」と「プロジェクトごとの状態」の分離を
最初に固める(最終フェーズで直そうとすると手戻りが最大になるため)。

- パス解決の共通モジュール(例: `scripts/ace_paths.py`)を作る。DB・コンパイル結果は
  利用側プロジェクトの `.claude/ace/` 配下(`CLAUDE_PROJECT_DIR` 基準)。このリポジトリ自身の
  開発でも同じパスを使う(dogfooding)
- セットアップスクリプト(例: `scripts/setup_db.py`)を作る。`db/schema.sql` から
  `.claude/ace/playbook.db` を初期化する。接続ヘルパーは `PRAGMA foreign_keys=ON` と
  `busy_timeout` を必ず設定すること(`docs/data-model.md`「DBの配置と接続時の約束」)
- `scripts/compile_skill.py` の空版を作る。出力先は `.claude/ace/playbook.md`。
  冒頭に「ブレット使用ログ」の指示文(`docs/feedback-pipeline.md`)を含むテンプレートから生成する
- 旧配置の `skills/playbook/SKILL.md` と `db/playbook.db` は廃止する(スキル経由の配信は
  行わない。`docs/architecture.md`「プレイブック本体」参照)
- `.claude-plugin/plugin.json` を実プラグインとして最低限動作する内容に仕上げる
- **完了条件**: セットアップスクリプト一発で `.claude/ace/playbook.db` が初期化され、
  空のプレイブックが `.claude/ace/playbook.md` としてコンパイルされる(中身は指示文ヘッダーのみでよい)

## Phase 1: 人間によるシードの登録

- `scripts/note_lesson.py` を実装する(`docs/feedback-pipeline.md` の仕様通り。
  `provenance='human'`, `pinned=1`, `status='active'` で直接書き込み、
  `playbook_deltas` に `human_note` を記録)
- スラッシュコマンド定義 `commands/note-lesson.md` を作成し、`/note-lesson` として
  呼び出せるようにする(スクリプトを置くだけではコマンドにならない)
- 数件、手動でこのリポジトリ自身の既知の注意点をシードとして登録してみる
- **完了条件**: 人間が登録したブレットが `provenance='human'`, `pinned=1`, `status='active'` で
  DBに入り、`scripts/compile_skill.py` で `.claude/ace/playbook.md` に反映されることを確認する

## Phase 2: フック配線(プレイブック注入とFB捕捉)

- `hooks/hooks.json` を作成し、プラグインのフックとして登録する(`.sh` を置くだけでは発火しない)
- `hooks/on-session-start.sh`: `SessionStart` で `.claude/ace/playbook.md` を追加コンテキストとして注入
- `hooks/on-post-tool-use.sh`: テスト/ビルドコマンドの失敗を検知し `pending_observations` へ
- `hooks/on-user-prompt-submit.sh`: 軽量なキーワード判定でユーザーの訂正コメントを検知し
  `pending_observations` へ
- **完了条件**: (1) 新規セッションでプレイブックの内容がコンテキストに注入されていること、
  (2) 意図的にテストを失敗させたセッション、および意図的に訂正コメントを送ったセッションの
  両方で、`pending_observations` にレコードが積まれること。いずれもフックが実際に発火して
  いることを確認する。この段階ではまだReflectorは呼ばない

## Phase 3: Reflector

- `agents/reflector.md`(プロンプト正本)を仕上げる。入力は `pending_observations`
  (該当セッション分)と、参照されたブレットの内容。出力は `docs/architecture.md` に示した
  形式のJSON
- `hooks/on-session-end.sh` を実装する(`SessionEnd` フック。`Stop` は応答ターンごとに
  発火するため使わない)。処理内容:
  1. `transcript_path` のJSONLを走査し `[applied_bullets:]` マーカーを抽出、観測に紐付け
  2. そのセッションの未消費観測を取得
  3. `claude -p`(ヘッドレス)でReflectorを1回起動し、差分JSONを取得
  4. 成功したら観測を `consumed=1` にする(失敗時は残して次回に持ち越し)
- **完了条件**: 意図的に失敗するテストを含むセッションを実行し、セッション終了時に
  妥当な差分JSON(operations)が出力されることを確認する

## Phase 4: Curator(決定的マージ)

- `scripts/curator_merge.py` を実装する。LLMを使わないこと(`CLAUDE.md`の非交渉の原則を参照)
  - 重複判定はv1ではテキスト類似度で行う(埋め込みは使わない。閾値・正規化ルールは
    `docs/data-model.md`「重複判定」に追記してから実装する)
  - 閾値超えなら既存ブレットのカウンター更新(`dedup_merge`)。pinnedブレットも吸収先になれる
  - 新規ブレットは `status='candidate'` で `playbook_bullets` に追加、`playbook_deltas` にも記録
  - `pinned=1` のブレットの内容・存在は一切変更しない(カウンター更新は可)
  - Reflector提案由来の差分は `eval_gate_status='pending'` として記録する
- **完了条件**: Phase 3で得た差分JSONを実際にDBへ反映し、`playbook_deltas` に履歴が残ること。
  加えて、重複判定・pin保護・candidate作成・delta記録を検証する**pytestのユニットテストが
  通ること**(Curatorは決定的ロジックなのでテストと相性が良い。以降のフェーズの回帰確認にも使う)

## Phase 5: 昇格・プルーニングとコンパイル本番版

- `docs/governance.md` の昇格条件(candidate → active)とプルーニング規則を実装する
  (ゲートスクリプト。`promote` / `prune` のdeltaを記録)
- `scripts/compile_skill.py` を本番版に拡張する: `active` は通常セクション、`candidate` は
  明示ラベル+件数上限付きの「候補(試験運用中)」セクション、pinnedブレットの
  `harmful_count` 蓄積の警告レポート
- **完了条件**: 複数回の疑似セッションを回し、(1) 候補セクションにcandidateが表示されること、
  (2) 昇格条件を満たしたブレットが本番セクションへ移ること、(3) プルーニング規則が
  発動することを確認する(pytest含む)

## Phase 6: スナップショットとロールバック

- `playbook_snapshots` への保存(`daily` / `promotion` / `manual`)を実装する
- 特定スナップショットへの復元、特定 `session_id` のdelta無効化の運用手順を
  `docs/governance.md` に追記する形で整備する
- **完了条件**: スナップショットからの復元が実際に動作することを確認する

## Phase 7: プラグイン化と配布

- ここまでの `commands/`, `agents/`, `hooks/`, `scripts/` を `.claude-plugin/plugin.json` を
  正本として1つのプラグインにまとめる
- 別リポジトリで `/plugin install` して動作することを確認する。特に、DB・コンパイル結果が
  **インストール先プロジェクトの** `.claude/ace/` に作られること(Phase 0のパス解決が
  正しく機能していること)を確認する
- 必要であれば `marketplace.json` を用意し、社内配布用のマーケットプレイスとして公開する

## 実装時の注意

- 各フェーズの完了条件は、次フェーズに進む前に必ず自分(Claude Code自身)で動作確認すること
- フックの登録は `hooks/hooks.json` が正本。スクリプトを追加・改名したら必ず登録も更新する
- 疑わしい場合は `CLAUDE.md` の「非交渉の原則」を優先する。速度よりも設計の一貫性を優先すること
- 実装が仕様と乖離する場合(例: 類似度閾値の具体的な値など、本ドキュメント群が明記していない
  実装詳細)は、対応する `docs/*.md` に追記してから実装に進むこと
