#!/usr/bin/env python3
"""
Phase 4 (docs/roadmap.md) で実装する。

Reflectorが出力したJSON操作を受け取り、db/schema.sql のテーブルへ
決定的なロジックで反映する。LLMは一切使用しないこと(CLAUDE.mdの非交渉の原則を参照)。

主な処理:
  - add: 埋め込み類似度で既存ブレットと重複判定し、閾値超えならカウンター更新のみ
  - mark_helpful / mark_harmful: 対象ブレットのカウンターを増分
  - pinned=1 のブレットは一切変更しない
  - 反映は eval_gate_status='pending' として記録し、即座にSKILL.mdへは反映しない
"""
raise NotImplementedError("docs/roadmap.md Phase 4 を参照して実装してください")
