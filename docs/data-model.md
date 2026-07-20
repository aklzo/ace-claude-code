# データモデル

実装の正本は `db/schema.sql` に置く。このファイルはその設計意図の説明。

## DBの配置と接続時の約束

スキーマの正本(`db/schema.sql`)はこのリポジトリ(プラグイン)に置くが、**実行時のDB実体は
利用側プロジェクトごと**に作られる。プレイブックの中身はプロジェクト固有データであり、
プラグイン本体に同梱できないためである。

- DB実体: `<プロジェクト>/.claude/ace/playbook.db`(`CLAUDE_PROJECT_DIR` を基準に解決する)
- コンパイル済みプレイブック: `<プロジェクト>/.claude/ace/playbook.md`
- このリポジトリ自身の開発(dogfooding)でも同じパスを使う
- `.claude/ace/` 配下は全てローカル状態であり、コミットさせない。初期化
  (`scripts/setup_db.py`)が `.claude/ace/.gitignore`(内容 `*`)を自動生成する
  (既存の `.gitignore` がある場合は上書きしない)

複数の書き手(各セッションのフック・Reflectorプロセス・Curatorスクリプト)が同じDBに
アクセスするため、接続時は必ず以下を守る。

- `PRAGMA journal_mode=WAL` — スキーマ初期化時に設定する(DBファイルに永続化される)
- `PRAGMA foreign_keys=ON` — **接続ごとに必要**(SQLiteはデフォルトでFKを強制しない)
- `PRAGMA busy_timeout=5000` 程度 — 接続ごとに設定し、同時書き込み時の即時エラーを避ける

## テーブル構成

### `playbook_bullets`(現在状態)

プレイブックの「今この瞬間の内容」を表す。Generatorへのコンパイル(playbook.md生成)は
このテーブルだけを参照すればよい。

| 列 | 意味 |
|---|---|
| `id` | 一意識別子。ACE論文のブレットIDに相当 |
| `section` | プレイブック内の分類(例: `testing`, `api-usage`, `pitfalls`) |
| `content` | 実際の知見・戦略・失敗パターンの記述 |
| `helpful_count` / `harmful_count` | Reflectorが「役に立った/害があった」と評価した累積回数 |
| `embedding` | 重複排除用の意味的埋め込みベクトル(バイナリ)。**v1では未使用**(後述「重複判定」) |
| `status` | `candidate` / `active` / `pruned`(後述)。物理削除はしない(ソフトデリート) |
| `provenance` | `human` / `curator`。どちらが作成したか |
| `pinned` | `1`の場合、内容と存在を自動処理から保護する(後述「pinnedの意味」) |
| `created_at` / `updated_at` | 監査用タイムスタンプ(`updated_at`はトリガーで自動更新) |

### statusの意味

- `candidate` — Curatorが追加した直後の状態。評価ゲート未通過。コンパイル時は明示ラベル付きの
  「候補(試験運用中)」セクションにのみ載る(`docs/governance.md` 参照)
- `active` — 昇格条件を満たした本番ブレット。通常のセクションにコンパイルされる
- `pruned` — ソフトデリート済み。コンパイル対象外だが行は残す

人間が `/note-lesson` で登録したブレットは評価ゲートを経由せず、最初から `active` とする。

### pinnedの意味(重要)

`pinned=1` のブレットで保護されるのは「**内容と存在**」であり、「観測の記録」ではない。

- **保護される**: Curatorによる内容の書き換え、自動プルーニング、重複統合で消される側になること
- **許可される**: `helpful_count` / `harmful_count` の更新。人間が自分の登録したルールの有効性を
  観察できるようにするためであり、カウンターがどう倒れてもpinnedブレットを自動で変更・削除しては
  ならない(`harmful_count` が蓄積した場合は人間へのレポート対象になるだけ。`docs/governance.md`)
- **許可される**: 重複排除の「吸収先」になること。Curatorの `add` がpinnedブレットと重複と
  判定された場合、新規追加せずpinnedブレット側のカウンターを加算する(内容は変更しない)

### `playbook_deltas`(追記専用の履歴ログ)

Curatorへの入力となった操作、および実際に適用された操作を、時系列で追記していく。
Gitではなくこのテーブルで履歴を管理する理由は `docs/governance.md` を参照。

| 列 | 意味 |
|---|---|
| `delta_id` | 一意識別子 |
| `session_id` | どのセッションに起因する変更か |
| `operation_type` | `add` / `update_counter` / `promote` / `prune` / `dedup_merge` / `human_note` |
| `target_bullet_id` | 対象ブレット(`add`の場合はNULL可) |
| `payload` | Reflectorが出したJSON操作そのもの、または人間の入力 |
| `source` | `reflector` / `curator` / `human`。Reflectorの提案由来か、Curator/ゲートの自動処理か、人間の直接操作か |
| `eval_gate_status` | `pending` / `passed` / `rejected` |
| `applied` | 実際にDBへ反映済みかどうか |

### Reflector出力とdelta操作の対応

Reflectorが出力する操作語彙と、DBに記録される `operation_type` の対応は以下の通り。

| 契機 | 記録されるdelta | 備考 |
|---|---|---|
| Reflectorの `add`(重複なし) | `add`(source=`reflector`) | 新規ブレットを `status='candidate'` で作成 |
| Reflectorの `add`(既存と重複) | `dedup_merge`(source=`reflector`) | 既存ブレットの `helpful_count` を加算(pinnedも吸収先になれる。内容は不変) |
| Reflectorの `mark_helpful` / `mark_harmful` | `update_counter`(source=`reflector`) | 対象ブレットのカウンターを増分 |
| 昇格条件の成立(`docs/governance.md`) | `promote`(source=`curator`) | `candidate` → `active` |
| プルーニング規則の発動 | `prune`(source=`curator`) | `status='pruned'` へ |
| `/note-lesson` による登録 | `human_note`(source=`human`) | `eval_gate_status='passed'` として記録 |

### `pending_observations`(未処理の観測データ)

`SessionEnd`フックが起動するまでの間、セッション中に発生したテスト失敗・人間のコメント・
明示的な教訓登録を一時的に貯めておくキュー。Reflectorが1セッション分をまとめて処理した後、
このテーブルの該当行は消費済み(`consumed=1`)としてマークする。Reflectorの実行に失敗した場合は
`consumed=0` のまま残り、次回に持ち越される。

| 列 | 意味 |
|---|---|
| `obs_id` | 一意識別子 |
| `session_id` | セッションID |
| `source` | `post_tool_use` / `user_prompt_submit` / `note_lesson` |
| `content` | 捕捉した生のテキスト・ログ |
| `used_bullet_ids` | そのセッションでGeneratorが参照したブレットIDのJSON配列(トランスクリプトの`[applied_bullets:]`マーカーから抽出。取得できる場合のみ) |
| `consumed` | Reflectorによる処理済みフラグ |

### `playbook_snapshots`(定期・昇格時のスナップショット)

日次(`daily`)、評価ゲート通過による本番昇格(`promotion`)、またはロールバック前などの
手動保存(`manual`)のタイミングで、その時点の`playbook_bullets`全体をJSONとして保存する。
任意時点の状態は「直近スナップショット + それ以降のdeltaログの再生」で復元できる
(event sourcing的な考え方)。

## 重複判定(v1はテキスト類似度、埋め込みは将来拡張)

`embedding` 列はスキーマに当初から用意しているが、**v1では使用しない**。埋め込みの生成には
埋め込みモデル(APIまたはローカルモデル)という追加依存が必要になり、プラグイン配布時の
セットアップ(APIキー・オフライン動作)を重くするためである。

v1では、正規化したテキスト同士の類似度による決定的な重複判定から始める。ブレット数は
高々数百件の想定であり、全件走査で十分性能が足りる(SQLiteにベクトル検索機構は不要)。

`scripts/curator_merge.py` が実装する具体ルール(変更時は本節を先に更新すること):

- **正規化**: Unicode NFKC正規化 → `casefold()` → 空白文字を全て除去 →
  記号(`。、,.!?:;()()[]「」`・引用符・バッククォート)を除去
- **類似度**: 正規化後テキストに対する `difflib.SequenceMatcher(None, a, b).ratio()`
- **閾値**: `0.8` 以上で重複とみなす
- **比較対象**: `status != 'pruned'` の全ブレット(セクションをまたいで比較する。
  同じ知見が別セクション名で提案されることがあるため)
- **吸収先の選択**: 類似度が最大のブレット。同率の場合はIDの小さい(古い)方
- **吸収時の処理**: 吸収先の `helpful_count` を+1(独立した再導出は支持の証拠とみなす。
  `docs/governance.md` の昇格条件「独立した再導出」に対応)。吸収先がpinnedでも
  カウンター加算は行うが、内容は一切変更しない

## ブレットのフォーマット例

```json
{
  "id": "b0042",
  "section": "testing",
  "content": "非同期処理のテストではモックのタイムアウトを明示的に設定しないとCIで不安定になる",
  "helpful_count": 6,
  "harmful_count": 0,
  "status": "active",
  "provenance": "curator",
  "pinned": false
}
```

人間が `/note-lesson` で直接登録した場合は `provenance='human'`, `pinned=1`, かつ評価ゲートを
経由せず最初から `status='active'` とし、以降Curatorの自動処理から内容と存在を保護する。
