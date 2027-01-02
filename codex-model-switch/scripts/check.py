"""Read local Codex evidence. No network requests and no transcript output."""
import argparse
import json
import os
import re
from contextlib import closing
from pathlib import Path
from uuid import UUID


def rollout(home, thread):
    for folder in ("sessions", "archived_sessions"):
        files = list((home / folder).rglob(f"*-{thread}.jsonl"))
        if len(files) > 1:
            raise ValueError("同一 ID 有多份记录，请检查本机日志。")
        if files:
            return files[0]
    raise ValueError("找不到会话记录，请检查 CODEX_HOME、ID 或等待写入。")


def records(path, thread):
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.endswith("\n"):
                break  # The writer may still be appending this event.
            row = json.loads(line)
            payload = row["payload"]
            if number == 1 or row["type"] == "session_meta":
                if row["type"] != "session_meta" or payload.get("id") != thread:
                    raise ValueError("会话元数据与目标 ID 不一致。")
            yield row["type"], payload


def latest_request(events):
    model = None
    for kind, data in events:
        if kind == "event_msg" and data.get("type") == "task_started":
            model = None
        if kind == "turn_context":
            model = data.get("model")
    return model


def progress(events, parent, primary, alternate):
    plan = (primary, alternate, primary)
    passed = []
    seen = set()
    origin_verified = False
    turn = None
    for kind, data in events:
        event = data.get("type") if kind == "event_msg" else None
        if event == "task_started":
            # A later delegation cannot turn a user-created chat into a new worker.
            if seen and not origin_verified:
                break
            turn = data["turn_id"]
            if not turn or turn in seen:
                raise ValueError("轮次 ID 缺失或重复。")
            seen.add(turn)
            contexts, usage = set(), set()
            prompted = False
            continue
        if not turn or data.get("turn_id") != turn:
            continue
        if event == "item_completed":
            item = data.get("item", {})
            if item.get("kind") == "delegation" and item.get("namespace") == "codex_app":
                source = f"<source_thread_id>{parent}</source_thread_id>"
                marker = f"<input>【独立工作会话｜问候 {len(passed) + 1}/3】"
                text = item.get("output") or ""
                prompted = source in text and marker in text
                if len(seen) == 1:
                    origin_verified = prompted
        elif kind == "turn_context":
            contexts.add(data.get("model"))
        elif kind == "token_usage_record":
            usage.add(data.get("model"))
        elif event == "task_complete":
            model = plan[len(passed)]
            reply = (data.get("last_agent_message") or "").strip()
            signature = rf"你好[！!。]?\s*\n\s*使用模型：\s*{re.escape(model)}"
            if (prompted and contexts == usage == {model}
                    and re.fullmatch(signature, reply, re.IGNORECASE)):
                passed.append({"turn": turn, "model": model})
                if len(passed) == len(plan):
                    break
            turn = None
    ready = len(passed) == len(plan)
    next_greeting = None
    if origin_verified and not ready:
        next_greeting = {"round": len(passed) + 1, "model": plan[len(passed)]}
    return {
        "origin_verified": origin_verified,
        "passed": passed,
        "ready": ready,
        "next_greeting": next_greeting,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=UUID, nargs="?", help="独立会话 ID，省略时查本轮请求型号")
    parser.add_argument("--parent", type=UUID, default=os.getenv("CODEX_THREAD_ID"))
    parser.add_argument("--primary", default="gpt-6.3-astra")
    parser.add_argument("--alternate", default="gpt-6.2-sol")
    args = parser.parse_args()
    if not args.parent:
        parser.error("请传入 --parent 或在 Codex 中运行。")
    if args.worker and args.parent == args.worker:
        parser.error("主会话和工作会话必须不同。")
    if args.primary.casefold() == args.alternate.casefold():
        parser.error("请指定两种不同的模型。")
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()
    thread = str(args.worker or args.parent)
    try:
        with closing(records(rollout(home, thread), thread)) as events:
            if args.worker:
                result = progress(events, str(args.parent), args.primary, args.alternate)
            else:
                result = {"requested_model": latest_request(events)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(f"核验失败（{type(error).__name__}），请检查会话 ID、日志格式和写入进度。")
    print(json.dumps(result))
    return 0 if result.get("ready", result.get("requested_model")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
