"""
Agent 回归评测（可选 live 模式）。

用法：
    python evals/run_eval.py            # 只做静态校验/提示
    python evals/run_eval.py --live     # 真实调用 Agent（需要 LLM + MCP + MongoDB）

输出 evals/report.json，失败时退出码非 0，可接 CI / 发布门禁。
"""
import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def load_cases() -> list[dict]:
    return json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))


async def run_live(cases: list[dict], tenant_id: str, user_id: str) -> dict:
    from src.api_view.agent_loader import agent_loader
    from src.api_view.api.chat import stream_chat_response

    report = {"cases": [], "passed": 0, "failed": 0}
    for case in cases:
        thread_id = f"eval-{case['id']}-{uuid.uuid4().hex[:6]}"
        tools, tokens, errors = [], [], []
        started = time.perf_counter()
        async for ev in stream_chat_response(
            case["message"], thread_id,
            user_id=user_id, username="评测", tenant_id=tenant_id,
        ):
            head = ev.split("\n", 1)[0]
            if head == "event: tool_start":
                data = json.loads(ev.split("data: ", 1)[1])
                tools.append(data.get("name"))
            elif head == "event: token":
                data = json.loads(ev.split("data: ", 1)[1])
                tokens.append(data.get("content", ""))
            elif head == "event: error":
                errors.append(ev)

        answer = "".join(tokens)
        elapsed = time.perf_counter() - started
        missing_tools = [t for t in case.get("expect_tools", []) if t not in tools]
        keyword_ok = any(k in answer for k in case.get("expect_any", [])) if case.get("expect_any") else True
        passed = not missing_tools and keyword_ok and not errors

        report["cases"].append({
            "id": case["id"],
            "passed": passed,
            "tools": tools,
            "missing_tools": missing_tools,
            "keyword_ok": keyword_ok,
            "errors": len(errors),
            "latency_s": round(elapsed, 2),
            "answer_len": len(answer),
        })
        report["passed" if passed else "failed"] += 1
        await agent_loader.delete_conversation(thread_id, tenant_id, user_id)

    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="真实调用 Agent")
    parser.add_argument("--tenant", default="eval-tenant")
    parser.add_argument("--user", default="eval-user")
    args = parser.parse_args()

    cases = load_cases()
    if not args.live:
        print(f"Loaded {len(cases)} eval cases. 使用 --live 执行真实回归。")
        return 0

    report = asyncio.run(run_live(cases, args.tenant, args.user))
    out = Path(__file__).parent / "report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
