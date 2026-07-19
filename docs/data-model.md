# データモデル

実装の正本は `db/schema.sql` に置く。このファイルはその設計意図の説明。

## テーブル構成

### `playbook_bullets`(現在状態)

プレイブックの「今この瞬間の内容」を表す。Generatorへのコンパイル(SKILL.md生成)は
このテーブルだけを参照すればよい。

| 列 | 意味 |
|---|---|
| `id` | 一意識別子。ACE論文のブレットIDに相当 |
| `section` | プレイブック内の分類(例: `testing`, `api-usage`, `pitfalls`) |
| `content` | 実際の知見・戦略・失敗パターンの記述 |
| `helpful_count` / `harmful_count` | Reflectorが「役に立った/害があった」と評価した累積回数 |
| `embedding` | 重複排除用の意味的埋め込みベクトル(バイナリ) |
| `status` | `active` / `pruned`。物理削除はしない(ソフトデリート) |
| `provenance` | `human` / `curator`。どちらが作成したか |
| `pinned` | `1`の場合、自動プルーニング・重複排除・自動書き換えの対象から除外する |
| `created_at` / `updated_at` | 監査用タイムスタンプ |

### `playbook_deltas`(追記専用の履歴ログ)

Curatorへの入力となった操作、および実際に適用された操作を、時系列で追記していく。
Gitではなくこのテーブルで履歴を管理する理由は `docs/governance.md` を参照。

| 列 | 意味 |
|---|---|
| `delta_id` | 一意識別子 |
| `session_id` | どのセッションに起因する変更か |
| `operation_type` | `add` / `update_counter` / `prune` / `dedup_merge` / `human_note` |
| `target_bullet_id` | 対象ブレット(`add`の場合はNULL可) |
| `payload` | Reflectorが出したJSON操作そのもの、または人間の入力 |
| `source` | `reflector` / `human` / `test_failure` |
| `eval_gate_status` | `pending` / `passed` / `rejected` |
| `applied` | 実際にDBへ反映済みかどうか |

### `pending_observations`(未処理の観測データ)

`Stop`フックが起動するまでの間、セッション中に発生したテスト失敗・人間のコメント・
明示的な教訓登録を一時的に貯めておくキュー。Reflectorが1セッション分をまとめて処理した後、
このテーブルの該当行は消費済みとしてマークする。

| 列 | 意味 |
|---|---|
| `obs_id` | 一意識別子 |
| `session_id` | セッションID |
| `source` | `post_tool_use` / `user_prompt_submit` / `note_lesson` |
| `content` | 捕捉した生のテキスト・ログ |
| `used_bullet_ids` | その時点でGeneratorが参照していたブレットIDのJSON配列(取得できる場合) |

### `playbook_snapshots`(定期・昇格時のスナップショット)

日次、または評価ゲート通過による本番昇格のタイミングで、その時点の`playbook_bullets`
全体をJSONとして保存する。任意時点の状態は「直近スナップショット + それ以降のdeltaログの再生」
で復元できる(event sourcing的な考え方)。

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

人間が `/note-lesson` で直接登録した場合は `provenance: "human"`, `pinned: true` とし、
以降Curatorの自動処理から保護する。
