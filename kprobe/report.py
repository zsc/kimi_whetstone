from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .storage import RunStore


def read_stats(run_dir: str) -> Dict[str, Any]:
    store = RunStore(run_dir, Path(run_dir).name)
    rounds = store.load_rounds()
    if not rounds:
        return {
            "run_dir": run_dir,
            "rounds": 0,
            "pass": 0,
            "fail": 0,
            "unsure": 0,
            "fail_rate": 0.0,
            "samples": [],
        }
    verdicts = [r.get("judge", {}).get("verdict") for r in rounds]
    fails = [r for r in rounds if r.get("judge", {}).get("verdict") == "FAIL"]
    return {
        "run_dir": run_dir,
        "rounds": len(rounds),
        "pass": verdicts.count("PASS"),
        "fail": verdicts.count("FAIL"),
        "unsure": verdicts.count("UNSURE"),
        "fail_rate": fails and (len(fails) / len(rounds)) or 0.0,
        "samples": fails[:20],
    }


def to_markdown(stats: Dict[str, Any]) -> str:
    out = [
        "# kprobe report",
        f"- run_dir: {stats['run_dir']}",
        f"- rounds: {stats['rounds']}",
        f"- PASS: {stats['pass']}",
        f"- FAIL: {stats['fail']}",
        f"- UNSURE: {stats['unsure']}",
        f"- fail_rate: {stats['fail_rate']:.3f}",
        "",
        "## Fail samples",
    ]
    for item in stats["samples"]:
        q = item.get("question", {}).get("text", "")
        tags = ",".join(item.get("question", {}).get("tags", []))
        reason = item.get("judge", {}).get("rationale", "")
        out.append(f"- round {item.get('round_id')}: `{q}` [{tags}] -> {reason}")
    return "\\n".join(out)


def print_json(stats: Dict[str, Any]) -> None:
    print(json.dumps(stats, ensure_ascii=False, indent=2))
