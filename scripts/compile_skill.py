#!/usr/bin/env python3
"""
Phase 0(空の初期版)/ Phase 5(昇格・候補セクション対応版)で実装する。

利用側プロジェクトの .claude/ace/playbook.db から .claude/ace/playbook.md へコンパイルする
(パス解決は Phase 0 の共通モジュールを使う。docs/data-model.md「DBの配置」参照)。

  - 冒頭に「ブレット使用ログ」の指示文ヘッダーを含める(docs/feedback-pipeline.md)
  - status='active' はセクションごとに helpful_count - harmful_count の高い順で本番セクションへ
  - status='candidate' は明示ラベル+件数上限付きの「候補(試験運用中)」セクションへ
  - pinnedブレットで harmful_count が蓄積したものは警告レポートを出す

詳細は docs/architecture.md「プレイブック本体」と docs/governance.md を参照。
"""
raise NotImplementedError("docs/roadmap.md Phase 0 / Phase 5 を参照して実装してください")
