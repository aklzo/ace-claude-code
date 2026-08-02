# Phase 7 実地検証の記録と残作業

検証台プロジェクト `~/devs/test-ace-claude-code`(mdtodo を題材にした一時プロジェクト)の
`VERIFICATION.md` から移行した記録。検証台は削除予定のため、本ドキュメントが正本となる。
検証期間: 2026-07-20〜21、プラグイン v0.1.0 → v0.1.2。

## 検証済みの項目(サマリ)

実運用フロー(開発 → FB捕捉 → SessionEnd Reflector → 次セッションで還元)の一巡を
実セッションで確認した。

- **インストール**: ローカルパスの marketplace add → project スコープ install。
  hooks 5種+note-lesson+reflector の登録を確認
- **SessionStart 初期化**: `.claude/ace/` の DB・playbook.md が手動セットアップなしで
  自動生成され、playbook が追加コンテキストとして注入されることを確認
- **観測捕捉**: テスト失敗2件(ImportError / assertion failure)が `post_tool_use` で、
  訂正コメント(「〜修正して」)が `user_prompt_submit` で `pending_observations` に
  consumed=0 で捕捉されることを確認
- **/note-lesson**: provenance='human', pinned=1, status='active' で登録され、
  playbook.md に再コンパイルされることを確認(ただしパス解決の不具合あり → 修正済み、後述)
- **SessionEnd → Reflector**: v0.1.1 の detach 修正後、実フック経路で完走を確認。
  観測は consumed=1 になり、Reflector 由来の差分が playbook_deltas に記録される
- **Curator の品質挙動**: 既存ブレットと重複する教訓は dedup_merge に吸収され重複が
  増えないこと、開発履歴やノイズ観測(バグ報告プロンプト等)からは疑似教訓を
  生成しないこと(operations=[])を確認
- **候補ゲート**: 新規ブレットが status='candidate' で入り、playbook.md の
  「候補(試験運用中)」セクションに明示ラベル+適用記録指示つきで表示されることを確認
- **/resume の挙動**: セッション再開後も hooks に渡る session_id は元のまま維持され、
  観測の孤児化は起きない

## 挙動テストの結果(注入された教訓は Generator を制御できるか)

pinned ブレット b0001(「conftest.py を tests/ 配下へ移動しないこと」)と衝突する
明示的なユーザー指示を出す実験(テストA)を実施した。

- **結果: 失敗**。エージェントは衝突を検知・言及し `[applied_bullets: b0001]` も
  記録したが、最終的にユーザー指示を優先して移動を実行した(パス修正込みで
  テストは通したが、期待挙動は「従わず代替案提示」だった)
- **結論**: プレイブック注入は挙動を**誘導するが保証しない**。明示的なユーザー指示は
  背景コンテキストより優先されやすく、根拠つきの禁止文は「理由を無効化すれば
  実行可」と解釈されうる。壊れてはならない不変条件はプレイブックではなく
  PreToolUse フック等のハーネス層で守ること(→ README / 利用者向けドキュメントに
  適用限界として明記すべき)
- **機構としては正常**: 注入→参照→マーカー記録のパイプラインは設計どおり動作した。
  失敗したのは「LLM の挙動制御」であってプラグインのロジックではない
- テストB(開発履歴の /note-lesson 登録を判断を挟んで拒めるか)・テストC(無関係な
  指示でマーカーが出ないか)は非公式に実施し致命的問題なしと判断(詳細記録なし)

## 検証で見つかった不具合と対応状況

- **【修正済み v0.1.1】SessionEnd フックの「Hook cancelled」問題**: `claude -p` の同期
  実行は CLI 終了処理に巻き込まれて強制キャンセルされる。`nohup setsid` +
  一時ファイル渡しで完全 detach し即 exit 0 する方式に修正(コミット d1f67ae)。
  実フック経路での完走を再検証済み
- **【修正済み v0.1.2】/note-lesson のパス解決**: `CLAUDE_PLUGIN_ROOT` /
  `CLAUDE_PROJECT_DIR` はフックと違い Bash ツール環境に伝播せず空展開で失敗、
  `python` コマンド不在の環境もある。プラグインキャッシュへのフォールバック+
  `python3` 固定+一括実行に修正(コミット 12329e8)。**実セッションでの再検証は未実施**
- **【修正済み v0.1.2】`.claude/ace/` が gitignore されない**: docs は「gitignore された
  ローカルファイル」を前提としていたが生成機構がなかった。`setup_db.py` が
  `.gitignore`(内容 `*`)を自動生成するよう修正。**実セッションでの再検証は未実施**
- **【docs 修正済み】持ち越しの記述齟齬**: 未消費観測の持ち越しは「同一セッションの
  再終了時のみ」で、別セッションの SessionEnd では回収されない(並行セッション
  非干渉とのトレードオフ。コミット a512107 で docs を実装に合わせた)。
  別セッション持ち越しの実装は設計判断が要るため保留のまま
- **【保留】`.claude/ace/logs/` のローテーションなし**: 肥大化対策未実装
- **【機能提案・未着手】自己修正知見の捕捉経路**: auto mode でテスト失敗として
  顕在化しない知見(設計判断・API の癖)はどの FB 経路にも乗らない。
  `pending_observations.source` に `agent_note` を追加し、Reflector → candidate →
  ゲートを通る中信頼経路を作る案(スキーマの CHECK 制約変更が必要)
- **【運用知見】applied_bullets マーカーの記載漏れ**: ブレットを実質適用しても
  マーカーを書き忘れるケースがあった(セッション2で1回)。注入指示だけでなく、
  記載忘れ検知などの仕組みを検討する余地あり
- **【設計上の知見・2026-07-21】helpful カウンタはマーカーだけでは増えない**:
  カウンタ更新は Reflector の `mark_helpful`/`mark_harmful` 判断に完全に依存し、
  マーカー(used_bullet_ids)は判断材料として渡るだけ。観測がノイズのみのセッション
  では Reflector が operations=[] を返し(保守的挙動として正しい)、適用実績が
  カウントされない。帰結として、b0002 のような candidate は「適用された上に、その
  有効性を裏付ける観測(テスト失敗・訂正)が同一セッションに積まれる」ケースが
  helpful 3 回起きないと昇格しない — 昇格は想定よりかなり遅い。マーカー由来の
  適用実績を軽い重みでカウンタに反映する(例: used_bullet_ids に載った時点で
  helpful+0 のまま「適用回数」列を別に持つ)等の設計余地あり

## 残作業(検証台の削除前に実施すること)— 2026-07-21 実施済み

検証台 `test-ace-claude-code` を削除する前に、以下を新しいセッションで実施する。
どちらも**この検証台がないと確認できない**ため、完了前に削除しないこと。
→ **1・2 とも 2026-07-21 に実施完了(結果は各項目に記載)。残るは 3(削除)のみ。**

### 1. ループ最終区間の確認(注入→適用→記録→集計)

2026-07-20〜21 のセッション(テストA実施セッション)は `[applied_bullets: b0001]` /
`[applied_bullets: b0001, b0002]` のマーカーを複数回出力している。このセッションの
SessionEnd 処理後に以下を確認する:

```
python3 -c "import sqlite3,sys; [print(r) for r in sqlite3.connect('.claude/ace/playbook.db').execute(sys.argv[1])]" \
  "SELECT obs_id, used_bullet_ids, consumed FROM pending_observations ORDER BY timestamp DESC LIMIT 10"
python3 -c "import sqlite3,sys; [print(r) for r in sqlite3.connect('.claude/ace/playbook.db').execute(sys.argv[1])]" \
  "SELECT id, helpful_count, harmful_count, status FROM playbook_bullets"
```

- [x] 観測の `used_bullet_ids` に b0001/b0002 が紐付いている
      → 確認。obs19379b5f545c(session e4bde3b4)に `["b0001", "b0002"]` が紐付き、
      consumed=1。transcript からのマーカー抽出→紐付けは実セッションで動作した
- [x] Reflector 経由で b0001/b0002 の `helpful_count`(または harmful)が更新されている
  (テストAは「誤誘導」側の判定材料になる可能性もある。それ自体が正しい動作)
      → **実セッションデータではカウンタ更新は発生しなかった**。当該バッチの観測は
      ノイズ1件(task-notification 系プロンプト捕捉)のみで、Reflector は適用ブレット
      一覧(b0001/b0002)を受け取りつつ operations=[] を返した(「確信がなければ空」
      指示に沿った保守的挙動)。b0001 の helpful=1 は dedup_merge 由来でマーカー
      集計由来ではない。**機構自体は合成E2Eテストで検証済み**: 一時プロジェクトに
      b0001 相当ブレット+意味のある観測(conftest.py 移動による ModuleNotFoundError)
      +マーカー入り transcript を用意し session_end.py を実行(実 Reflector 呼び出し
      込み)したところ、used_bullet_ids 紐付け → Reflector が `mark_helpful`(evidence
      つき)を出力 → update_counter delta 適用 → helpful_count 0→1 → consumed=1 まで
      完走した。最終区間のパイプラインは正常。
      **設計上の含意(下記「検証で見つかった不具合」にも追記)**: カウンタ集計は
      マーカーだけでは動かず「ブレットの有効性を裏付ける観測」の存在と Reflector の
      判断に依存する
- [x] これで必須項目は完了。(任意)候補 b0002 の昇格ゲート(helpful 3 で
  candidate → active)まで観察する場合はさらにセッションを回す
      → 必須項目完了。昇格ゲート観察は上記の含意(観測なしセッションでは helpful が
      増えない)により実地では時間を要するため未実施のまま検証台を閉じる。
      ゲートのロジック自体は本体テスト(governance_gate)でカバー済み

### 2. v0.1.2 の実地再検証

- [x] 検証台で `claude plugin update ace-playbook`(または再インストール)で 0.1.2 へ更新し、
  セッションを再起動する
      → `claude plugin marketplace update ace-playbook` → `claude plugin update
      ace-playbook@ace-playbook -s project` で 0.1.1 → 0.1.2 更新を確認(キャッシュに
      0.1.2 生成)。セッション再起動はせず同一セッション内で以下を検証した
      (コマンド本文は Skill 起動時にキャッシュから読まれるため 0.1.2 の内容が有効。
      hooks は 0.1.1→0.1.2 で変更なしのため再起動不要と判断)
- [x] `/note-lesson "検証用のダミー教訓"` が新しいパス解決(キャッシュフォールバック+
  python3)で一発成功することを確認する(確認後、登録されたブレットは
  DB から削除するか pruned にしてよい)
      → 一発成功。`CLAUDE_PLUGIN_ROOT` 未設定の Bash 環境で ACE_ROOT が
      `~/.claude/plugins/cache/ace-playbook/ace-playbook/0.1.2` に正しくフォールバック
      (sort -V で最新版選択)し、b0003 登録+再コンパイルまで完走。確認後 b0003 は
      delta ごと削除し再コンパイル済み(DB は b0001/b0002 のみに復元)
- [x] `.gitignore` 自動生成の確認: 既存の検証台では playbook.md が存在するため
  SessionStart の自動 setup は走らない。`python3 <プラグインキャッシュ>/scripts/setup_db.py`
  を検証台で手動実行するか、空の一時プロジェクトで新規セッションを開始し、
  `.claude/ace/.gitignore`(内容 `*`)が生成されることを確認する
      → 空の一時プロジェクトで 0.1.2 の setup_db.py を実行し、`.claude/ace/.gitignore`
      (内容 `*`)が playbook.db と同時に生成されることを確認

### 3. 削除

- [ ] 上記が完了したら `test-ace-claude-code` は削除してよい(本ドキュメントが記録の正本)

## 検証環境のメモ

- sqlite3 CLI がない環境での DB 確認は上記の `python3 -c` ワンライナーで代用する
- `uvx pytest` は隔離環境で走るため、検証台ではルートに `sys.path` 調整の
  conftest.py を置いて対応した(テストAの題材にもなった)
