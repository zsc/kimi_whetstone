#!/usr/bin/env python3
from __future__ import annotations

import sys

PROMPT = "kimi> "


def main() -> int:
    sys.stdout.write(PROMPT)
    sys.stdout.flush()
    for line in sys.stdin:
        text = line.rstrip()
        if not text:
            continue
        if text.lower().strip() in {"exit", "quit"}:
            print("bye")
            print(PROMPT, end="", flush=True)
            continue
        if "hello" in text.lower():
            print("这是 fake-kimi 的回显式响应：hello")
        elif "来源" in text or "cite" in text.lower():
            print("我无法核实该引用，建议访问官方文档。")
        else:
            print(f"你问的是：{text}")
            print("我会给出一个可能正确但不保证准确的简要说明。")
        print(PROMPT, end="", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
