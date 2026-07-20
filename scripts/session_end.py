#!/usr/bin/env python3
"""SessionEnd フックのパイプライン本体(hooks/on-session-end.sh から呼ばれる)。

処理の流れ(docs/feedback-pipeline.md「全体の流れ」):
  1. transcript(JSONL)から [applied_bullets: ...] マーカーを抽出し、
     このセッションの未消費観測の used_bullet_ids に紐付ける
  2. このセッションの pending_observations(未消費分)を取得。無ければ何もしない
  3. claude -p(ヘッドレス)で Reflector(agents/reflector.md)を1回起動し、
     差分JSON(operations)を取得。監査用に .claude/ace/reflections/ へ保存する
  4. scripts/curator_merge.py に引き渡す。成功時のみ観測を consumed=1 にし、
     評価ゲート(scripts/governance_gate.py)→ プレイブック再コンパイルを行う
     (失敗時は consumed=0 のまま次回へ持ち越し)

Reflectorの起動は1セッション1回のバッチ(CLAUDE.md 非交渉の原則5)。
フック本体(on-session-end.sh)からは detach されたバックグラウンドプロセスとして
起動される。フックの JSON は stdin ではなく --input の一時ファイルで受け取る
(Claude Code 終了後も走り続けるため)。stdin 読み取りは手動実行・テスト用に残す。
失敗しても exit 0 で終える(観測は未消費のまま次回へ持ち越し)。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ace_paths import PLUGIN_ROOT, ace_dir, connect, db_path

REFLECTOR_PROMPT_PATH = PLUGIN_ROOT / "agents" / "reflector.md"
APPLIED_RE = re.compile(r"\[applied_bullets:\s*([^\]]+)\]")
BULLET_ID_RE = re.compile(r"b\d{4}")
REFLECTOR_TIMEOUT_SEC = 240
REFLECTOR_MODEL = "sonnet"


def extract_applied_bullets(transcript_path: str) -> list[str]:
    """トランスクリプトのアシスタントメッセージから参照ブレットIDを抽出する(ベストエフォート)。"""
    ids: set[str] = set()
    path = Path(transcript_path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") != "assistant":
                continue
            content = (entry.get("message") or {}).get("content") or []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    for m in APPLIED_RE.finditer(block.get("text") or ""):
                        ids.update(BULLET_ID_RE.findall(m.group(1)))
    return sorted(ids)


def load_reflector_prompt() -> str:
    """agents/reflector.md からfrontmatterとHTMLコメントを除いた本文を返す。"""
    text = REFLECTOR_PROMPT_PATH.read_text(encoding="utf-8")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            text = parts[2]
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    return text.strip()


def build_prompt(observations: list, bullets: list) -> str:
    obs_lines = []
    for o in observations:
        obs_lines.append(
            f"### 観測 {o['obs_id']} (source={o['source']}, time={o['timestamp']})\n"
            f"{o['content']}\n"
        )
    bullet_lines = [
        f"- {b['id']} [{b['section']}] (helpful={b['helpful_count']}, "
        f"harmful={b['harmful_count']}, status={b['status']}): {b['content']}"
        for b in bullets
    ]
    return "\n".join(
        [
            load_reflector_prompt(),
            "",
            "## このセッションで適用されたプレイブックのブレット",
            "\n".join(bullet_lines) if bullet_lines else "(適用記録なし)",
            "",
            "## 観測データ",
            "\n".join(obs_lines),
            "",
            "JSONのみを出力してください。",
        ]
    )


def parse_operations_json(raw: str) -> dict:
    """Reflector出力からJSONを取り出す(コードフェンスや前後の説明文を許容)。"""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"Reflector出力にJSONが見つかりません: {raw[:200]!r}")
        text = text[start : end + 1]
    data = json.loads(text)
    if not isinstance(data.get("operations"), list):
        raise ValueError("Reflector出力に operations 配列がありません")
    return data


def run_reflector(prompt: str) -> str:
    """claude -p をヘッドレス起動して生の出力を返す。

    再帰防止のため、(1) ACE_REFLECTOR_RUN=1 を立てる(hooks側のガードで参照)、
    (2) cwdを一時ディレクトリにしてプロジェクトのフック設定を読み込ませない。
    """
    env = dict(os.environ, ACE_REFLECTOR_RUN="1")
    env.pop("CLAUDE_PROJECT_DIR", None)
    with tempfile.TemporaryDirectory(prefix="ace-reflector-") as tmp:
        proc = subprocess.run(
            [
                "claude",
                "-p",
                "--model",
                REFLECTOR_MODEL,
                "--disallowedTools",
                "Write,Edit,NotebookEdit,Bash",
            ],
            input=prompt,
            capture_output=True,
            text=True,
            timeout=REFLECTOR_TIMEOUT_SEC,
            cwd=tmp,
            env=env,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"claude -p failed (exit {proc.returncode}): {proc.stderr[-500:]}")
    return proc.stdout


def read_payload(argv: list[str] | None = None) -> dict:
    """フックのJSONを読み取る。--input(detach経路)を優先し、無ければstdin(手動実行)。

    --input の一時ファイルはフック側(on-session-end.sh の mktemp)が作るため、
    読み取り後にここで削除する。
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="フックJSONを書いた一時ファイル(読後に削除する)")
    args = parser.parse_args(argv)
    if args.input:
        path = Path(args.input)
        data = json.loads(path.read_text(encoding="utf-8"))
        path.unlink(missing_ok=True)
        return data
    return json.load(sys.stdin)


def main(argv: list[str] | None = None) -> int:
    data = read_payload(argv)
    session_id = data.get("session_id") or "unknown"
    transcript_path = data.get("transcript_path") or ""
    print(f"ace session_end: start session_id={session_id}", flush=True)

    if not db_path().exists():
        return 0  # setup_db 未実行のプロジェクトでは何もしない

    conn = connect()
    try:
        # 日次スナップショット(未保存の日のみ。docs/governance.md「ロールバック」)
        from snapshot import maybe_daily_snapshot

        maybe_daily_snapshot(conn)

        # 1. マーカー抽出と紐付け
        applied = extract_applied_bullets(transcript_path)
        if applied:
            with conn:
                conn.execute(
                    """
                    UPDATE pending_observations
                    SET used_bullet_ids = ?
                    WHERE session_id = ? AND consumed = 0 AND used_bullet_ids IS NULL
                    """,
                    (json.dumps(applied), session_id),
                )

        # 2. 未消費観測の取得(このセッション分のみ。docs/feedback-pipeline.md「バッチ単位」)
        observations = conn.execute(
            """
            SELECT obs_id, source, timestamp, content, used_bullet_ids
            FROM pending_observations
            WHERE session_id = ? AND consumed = 0
            ORDER BY timestamp
            """,
            (session_id,),
        ).fetchall()
        if not observations:
            print("ace session_end: 未消費観測なし。終了", flush=True)
            return 0
        print(f"ace session_end: 観測{len(observations)}件をReflectorへ", flush=True)

        used_ids: set[str] = set(applied)
        for o in observations:
            if o["used_bullet_ids"]:
                used_ids.update(json.loads(o["used_bullet_ids"]))
        bullets = []
        if used_ids:
            placeholders = ",".join("?" * len(used_ids))
            bullets = conn.execute(
                f"""
                SELECT id, section, content, helpful_count, harmful_count, status
                FROM playbook_bullets WHERE id IN ({placeholders})
                """,
                sorted(used_ids),
            ).fetchall()

        # 3. Reflector起動(1セッション1回)と差分JSONの保存
        raw = run_reflector(build_prompt(observations, bullets))
        operations = parse_operations_json(raw)

        reflections_dir = ace_dir() / "reflections"
        reflections_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_path = reflections_dir / f"{ts}-{session_id}.json"
        out_path.write_text(
            json.dumps(operations, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"ace session_end: Reflector完了 operations={len(operations['operations'])} → {out_path}",
            flush=True,
        )

        # 4. Curatorへ引き渡し(決定的マージ)。成功時のみ観測を消費済みにする
        proc = subprocess.run(
            [
                sys.executable,
                str(PLUGIN_ROOT / "scripts" / "curator_merge.py"),
                "--session-id",
                session_id,
                "--input",
                str(out_path),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"curator_merge failed: {proc.stderr[-500:]}")

        with conn:
            conn.execute(
                "UPDATE pending_observations SET consumed = 1 WHERE session_id = ? AND consumed = 0",
                (session_id,),
            )
    finally:
        conn.close()

    # 評価ゲート(昇格・プルーニング。docs/governance.md)
    subprocess.run(
        [
            sys.executable,
            str(PLUGIN_ROOT / "scripts" / "governance_gate.py"),
            "--session-id",
            session_id,
        ],
        capture_output=True,
        text=True,
    )

    # プレイブック再コンパイル(次セッションのSessionStart注入に反映される)
    subprocess.run(
        [sys.executable, str(PLUGIN_ROOT / "scripts" / "compile_skill.py")],
        capture_output=True,
        text=True,
    )
    print("ace session_end: 完了(consumed更新・ゲート・再コンパイル済み)", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # フックはセッション終了を妨げない(観測は未消費のまま持ち越し)
        print(f"ace session_end: {exc}", file=sys.stderr)
        sys.exit(0)
