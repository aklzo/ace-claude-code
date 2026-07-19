#!/usr/bin/env python3
"""PostToolUse / UserPromptSubmit フックから呼ばれ、観測を pending_observations へ記録する。

LLMを使わない軽量判定(docs/feedback-pipeline.md)。誤検知は許容し、取りこぼしを
避ける側に倒す(Reflectorがバッチ処理時に不採用にすればよい)。
フックとして動くため、いかなる失敗でも exit 0 で終えてセッションを妨げない。
"""

import argparse
import json
import re
import sys
import uuid

from ace_paths import connect, db_path

TEST_CMD_RE = re.compile(
    r"\b(pytest|unittest|npm\s+(?:run\s+)?(?:test|build)|npx\s+(?:jest|vitest)"
    r"|yarn\s+test|pnpm\s+test|jest|vitest|go\s+test|cargo\s+(?:test|build)"
    r"|make\s+(?:test|build|check)|tox|rspec|mvn\s+(?:test|verify)"
    r"|gradlew?\s+(?:test|build)|tsc\b)"
)
FAILURE_RE = re.compile(
    r"(FAILED|FAILURES|failed|ERROR|Error:|Traceback|AssertionError|✗|✖|exit code [1-9])"
)
CORRECTION_RE = re.compile(
    r"(違う|ちがう|そうじゃな|間違|誤り|誤って|バグ|不具合|直して|修正して|やり直"
    r"|戻して|ではなく|おかしい|壊れ|wrong|incorrect|bug|broken|mistake|revert)",
    re.IGNORECASE,
)

TAIL_LIMIT = 2000  # Reflectorが読みやすい分量に抑える(全文は記録しない)


def handle_post_tool_use(data: dict) -> str | None:
    """PostToolUse(成功時)と PostToolUseFailure(失敗時)の両方を処理する。

    Claude CodeのPostToolUseはツール成功時にしか発火しない。exit code非0の
    テストコマンドは PostToolUseFailure として届き、出力は tool_response ではなく
    `error` フィールド(文字列)に入る。両イベントを同じスクリプトに配線している
    (hooks/hooks.json 参照)。
    """
    if data.get("tool_name") != "Bash":
        return None
    command = (data.get("tool_input") or {}).get("command", "")
    if not TEST_CMD_RE.search(command):
        return None

    if data.get("hook_event_name") == "PostToolUseFailure":
        if data.get("is_interrupt"):
            return None  # ユーザー中断は失敗シグナルではない
        tail = str(data.get("error") or "")[-TAIL_LIMIT:]
        return f"[command] {command}\n[output tail]\n{tail}"

    # PostToolUse(exit 0)でも出力に失敗痕跡があれば拾う(パイプで exit code が
    # 隠れるケースなど)。それ以外は記録しない。
    resp = data.get("tool_response")
    if isinstance(resp, dict):
        text = "\n".join(str(resp.get(k) or "") for k in ("stdout", "stderr"))
    else:
        text = str(resp or "")
    tail = text[-TAIL_LIMIT:]
    if not FAILURE_RE.search(tail):
        return None
    return f"[command] {command}\n[output tail]\n{tail}"


def handle_user_prompt_submit(data: dict) -> str | None:
    prompt = data.get("prompt") or ""
    if not CORRECTION_RE.search(prompt):
        return None
    return prompt[:TAIL_LIMIT]


HANDLERS = {
    "post_tool_use": handle_post_tool_use,
    "user_prompt_submit": handle_user_prompt_submit,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, choices=sorted(HANDLERS))
    args = parser.parse_args()

    data = json.load(sys.stdin)
    content = HANDLERS[args.source](data)
    if content is None:
        return 0
    if not db_path().exists():
        return 0  # プラグイン導入済みだが setup_db 未実行のプロジェクトでは静かに何もしない

    session_id = data.get("session_id") or "unknown"
    conn = connect()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO pending_observations (obs_id, session_id, source, content)
                VALUES (?, ?, ?, ?)
                """,
                (f"obs{uuid.uuid4().hex[:12]}", session_id, args.source, content),
            )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # フックはセッションを妨げない(記録失敗は握りつぶして警告のみ)
        print(f"ace capture_observation: {exc}", file=sys.stderr)
        sys.exit(0)
