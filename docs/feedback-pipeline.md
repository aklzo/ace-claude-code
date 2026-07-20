# フィードバックパイプライン

「フィードバックは必ずしも人間でなくてよい」という前提のもと、機械的なシグナル(テスト失敗など)
と人間のシグナル(訂正コメント)の両方を、コストを抑えつつ確実に拾い上げるための配線を定義する。

## 全体の流れ

```
[セッション開始時]
  SessionStart フック(hooks/on-session-start.sh)
    → コンパイル済みプレイブック(.claude/ace/playbook.md)を追加コンテキストとして注入

[開発中]
  PostToolUse フック ──┐
  UserPromptSubmit フック ──┤→ pending_observations に軽量に記録(LLM不使用)
  /note-lesson コマンド ──┘

[セッション終了時]
  SessionEnd フック(hooks/on-session-end.sh)
    → stdin の JSON を一時ファイルに退避し、scripts/session_end.py を detach 起動して即 exit 0
      (Claude Code は CLI 終了時に実行中フックを強制キャンセルするため、数分かかる
      claude -p の同期実行では完走できない。ログは .claude/ace/logs/ に残る)
  scripts/session_end.py(バックグラウンド)
    → トランスクリプトから [applied_bullets:] マーカーを抽出し、観測に紐付け
    → そのセッションの pending_observations(未消費分)をまとめて取得
    → claude -p(ヘッドレス)で Reflector を1回だけ起動(バッチ処理)
    → 差分JSON(operations)を取得
    → scripts/curator_merge.py が決定的にDBへ反映
      (新規ブレットは status='candidate'、差分は eval_gate_status='pending' として)
```

フックはプラグインの `hooks/hooks.json` に登録して初めて発火する(`.sh` ファイルを置くだけでは
動かない)。登録は `docs/roadmap.md` Phase 2 で行う。

## 3つのFB源とそれぞれの配線

### 1. テスト・ビルドの失敗(機械的シグナル)

`PostToolUse` / `PostToolUseFailure` の両フックで、テスト/ビルドコマンド(`pytest`,
`npm test` など)にマッチさせる。matcherは `Bash` とし、コマンド文字列の判定と失敗判定は
スクリプト内で行う。

**両イベントの登録が必須である点に注意**(実セッションで確認済みの挙動)。

- `PostToolUse` はツールが**成功したときにしか発火しない**。exit code非0で終わった
  テストコマンドはこのイベントに届かない
- exit code非0の失敗は `PostToolUseFailure` として届く。このとき出力は
  `tool_response`(Noneになる)ではなく `error` フィールド(文字列)に入る。
  `is_interrupt=true`(ユーザー中断)は失敗シグナルとして扱わない
- `PostToolUse` 側は、パイプ等でexit codeが隠れたケースの保険として、stdout/stderrに
  失敗痕跡(`FAILED` 等)がある場合のみ記録する

exit codeと、stdout/stderrの末尾(全文ではなく、後続のReflectorが読みやすい程度の分量)を
`pending_observations` に `source='post_tool_use'` として書き込む。この時点ではLLMを
呼び出さない。失敗のたびにReflectorを起動するとコストが跳ね上がるため、まず記録に徹する。

### 2. 人間の訂正コメント

`UserPromptSubmit` フックで次のユーザー発言を捕捉する。ただし全ての発言を無条件に
FB候補として扱うと、Reflector起動コストが過大になる。フックスクリプト内で軽量な
判定をかけ、該当しそうなものだけを `source='user_prompt_submit'` として記録する。
判定の材料は例えば以下(いずれもLLM不使用)。

- 訂正を示唆する語(「違う」「そうじゃなくて」「バグ」など)の有無
- 直前のツール実行が失敗直後かどうか(このフックはプロンプト本文しか受け取らないため、
  `pending_observations` の同一セッション直近レコードを見て判定する)

この判定は誤検知を許容してよい(取りこぼしの方が損失が大きいため)。Reflectorが
バッチ処理の際に「これは実質的な訂正ではなかった」と判断すれば、単に採用しないだけでよい。

### 3. 人間が明示的に登録する高信頼の教訓

`/note-lesson "説明"` というスラッシュコマンド(プラグインの `commands/note-lesson.md`)を
用意する。これは人間が「これは重要な教訓だ」と明示的にマークする経路である。

この経路で登録された内容は、Reflectorのバッチ処理を経由させず、`scripts/note_lesson.py` から
直接 `playbook_bullets` に `provenance='human'`, `pinned=1`, `status='active'` として書き込む。
評価ゲートも経由しない(`playbook_deltas` には `human_note` / `eval_gate_status='passed'` として
記録する。`docs/data-model.md` の対応表を参照)。

## ブレット使用ログ(Generator側の対応)

Reflectorが「どのブレットが成功/失敗に寄与したか」を判断するには、そのセッションで
Generatorが実際にどのブレットを参照したかの情報が要る。コンパイル済み `playbook.md` の
冒頭(毎セッション注入される)に、以下のような指示を含めておく。

> このプレイブックのいずれかのセクションを適用した場合、作業ログの末尾に
> `[applied_bullets: b0012, b0042]` の形式で参照したブレットIDを記録すること。

### マーカーの捕捉方法

`SessionEnd` フックはstdinのJSONでトランスクリプトのパス(`transcript_path`)を受け取る。
フックスクリプトはこのJSONL形式のトランスクリプトを走査し、アシスタントメッセージ中の
`[applied_bullets: ...]` マーカーを正規表現で抽出して、そのセッションの観測の
`used_bullet_ids` に紐付ける。

マーカーはベストエフォートである(モデルが毎回律儀に出力する保証はない)。欠落している場合、
Reflectorはトランスクリプト全体から推測するしかなく、信用割り当ての精度が落ちることを許容する
(`docs/architecture.md` 参照)。

## バッチ単位

Reflectorの起動は `SessionEnd` フックによる**1セッション1回**を基本とする。ツール呼び出しの
たびに起動しない。これはACE論文における「バッチサイズ1(1クエリごとに1つの差分コンテキストを
構築)」の考え方に対応させたもので、ここでの「1クエリ」を「1セッション」に読み替えている。

注意点:

- `Stop` フックは「セッション終了時」ではなく「アシスタントの応答ターンごと」に発火するため、
  トリガーには使わない(使うと1セッション中にReflectorが何度も起動してしまう)
- 同じプロジェクトで複数セッションが並行している場合も、各`SessionEnd`は自分の
  `session_id` に紐づく観測だけを処理するため干渉しない
- Reflector(`claude -p`)の実行が失敗した場合、観測は `consumed=0` のまま残り、
  **同じセッションを再開(`/resume`)して終了したとき**に持ち越して再処理される。
  別セッションの `SessionEnd` では回収されない(`session_end.py` は自分の `session_id` の
  観測だけを処理する)。「未消費の観測を無条件に全部拾う」方式にすれば別セッションからも
  回収できるが、上記の並行セッション非干渉と衝突するため、意図的に保守側へ倒している

## 信頼度による扱いの差

| FB源 | 信頼度 | 評価ゲート |
|---|---|---|
| `/note-lesson`(人間の明示登録) | 高 | 経由しない(最初から `status='active'`, `pinned=1`) |
| `user_prompt_submit`(人間の自然な訂正) | 中 | 通常のゲートを適用(`candidate` から開始) |
| `post_tool_use`(テスト失敗) | 中〜高(機械的で客観的) | 通常のゲートを適用(`candidate` から開始) |

評価ゲート(候補セクションと昇格条件)そのものの設計は `docs/governance.md` を参照。
