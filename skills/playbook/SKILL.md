---
name: playbook
description: "【廃止予定】プレイブックの配信はスキル経由ではなくSessionStartフック注入(.claude/ace/playbook.md)に変更された。docs/architecture.md参照。"
---

# 【廃止予定】プロジェクトプレイブック(旧配信経路)

設計改訂により、プレイブックの配信経路はこのスキルから **`SessionStart` フックによる
`.claude/ace/playbook.md` の注入** に変更された(スキルのdescription駆動の読み込みは、
毎セッション参照されるべきプレイブックの経路として信頼できないため。
`docs/architecture.md`「プレイブック本体」参照)。

このディレクトリは `docs/roadmap.md` Phase 0 の実装時に削除する。
「ブレット使用ログ」の指示文(`[applied_bullets: ...]`)は、コンパイル済み playbook.md の
ヘッダーテンプレートに移管する(`docs/feedback-pipeline.md` 参照)。
