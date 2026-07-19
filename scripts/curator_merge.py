#!/usr/bin/env python3
"""
Phase 4 (docs/roadmap.md) で実装する。

Reflectorが出力したJSON操作を受け取り、db/schema.sql のテーブルへ
決定的なロジックで反映する。LLMは一切使用しないこと(CLAUDE.mdの非交渉の原則を参照)。

主な処理(操作語彙とdeltaの対応表は docs/data-model.md を参照):
  - add: テキスト類似度で既存ブレットと重複判定(v1は埋め込み不使用。docs/data-model.md「重複判定」)
    - 閾値超え → 既存ブレットのカウンター更新(dedup_merge)。pinnedも吸収先になれる(内容は不変)
    - 重複なし → status='candidate' で新規追加
  - mark_helpful / mark_harmful: 対象ブレットのカウンターを増分(update_counter。pinnedも対象)
  - pinned=1 のブレットの内容・存在は一切変更しない(カウンター更新のみ可)
  - 全操作を playbook_deltas に追記。Reflector提案由来は eval_gate_status='pending' とする
    (昇格・プルーニングは Phase 5 のゲートスクリプトが行う)
"""
raise NotImplementedError("docs/roadmap.md Phase 4 を参照して実装してください")
