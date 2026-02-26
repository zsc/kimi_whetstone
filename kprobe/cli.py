from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from .config import AppConfig, dump_config, load_config, merge_config
from .judge import evaluate as judge_evaluate
from .report import read_stats, print_json, to_markdown
from .runner import RoundManager
from .session import KimiSession
from .storage import RunStore
from .utils import now_iso


def _build_default_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kprobe")
    parser.add_argument("--config", default=None, help="Config YAML path")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="Run multi-round exploration")
    run.add_argument("--cmd", default=None, help="Command for Kimi CLI")
    run.add_argument("--rounds", type=int, default=None, help="Number of rounds")
    run.add_argument("--seed", type=int, default=None, help="Seed for generator")
    run.add_argument("--out", default=None, help="Output directory")
    run.add_argument("--resume", default=None, help="Resume existing run")
    run.add_argument("--judge", default=None, choices=["rules", "llm", "hybrid"])
    run.add_argument("--embedding", default=None, choices=["on", "off"])
    run.add_argument("--kg", default=None, choices=["on", "off"])
    run.add_argument("--pty", default=None, choices=["true", "false"])

    ask = sub.add_parser("ask", help="Single question debug mode")
    ask.add_argument("question", help="Question text")
    ask.add_argument("--out", default=None, help="Optional output directory")
    ask.add_argument("--cmd", default=None, help="Command for Kimi CLI")
    ask.add_argument("--judge", default="rules", choices=["rules", "llm", "hybrid"])
    ask.add_argument("--pty", default=None, choices=["true", "false"])

    report = sub.add_parser("report", help="Generate a report from existing run")
    report.add_argument("run_dir", help="Run directory")
    report.add_argument("--json", action="store_true", help="Print raw JSON")
    return parser


def _bool_arg(value: str | None) -> bool | None:
    if value is None:
        return None
    return value.lower() in {"1", "true", "yes", "on"}


def _resolve_arg(args: Any, key: str, default: Any) -> Any:
    value = getattr(args, key, None)
    if value is None:
        return default
    return value


def _apply_overrides(cfg: AppConfig, args: Any) -> AppConfig:
    payload = dump_config(cfg)

    if _resolve_arg(args, "cmd", None) is not None:
        payload["kemi_under_test"]["cmd"] = _resolve_arg(args, "cmd", payload["kemi_under_test"]["cmd"])

    pty_value = _resolve_arg(args, "pty", None)
    if pty_value is not None:
        payload["kemi_under_test"]["use_pty"] = bool(_bool_arg(pty_value))

    if _resolve_arg(args, "rounds", None) is not None:
        payload["run"]["rounds"] = _resolve_arg(args, "rounds", payload["run"]["rounds"])

    if _resolve_arg(args, "seed", None) is not None:
        payload["run"]["seed"] = _resolve_arg(args, "seed", payload["run"]["seed"])

    if _resolve_arg(args, "out", None) is not None:
        payload["run"]["out_dir"] = _resolve_arg(args, "out", payload["run"]["out_dir"])

    if _resolve_arg(args, "judge", None) is not None:
        payload["judge"]["mode"] = _resolve_arg(args, "judge", payload["judge"]["mode"])

    embedding_arg = _resolve_arg(args, "embedding", None)
    if embedding_arg is not None:
        payload["dedup"]["embedding"]["enabled"] = bool(_bool_arg(embedding_arg))

    if _resolve_arg(args, "kg", None) is not None:
        payload.setdefault("kg", {})["enabled"] = bool(_bool_arg(_resolve_arg(args, "kg", "off")))

    return merge_config(payload)


def main(argv: list[str] | None = None) -> int:
    parser = _build_default_parser()
    args = parser.parse_args(argv)

    base_cfg = load_config(args.config)
    if args.command == "run":
        return _run(args, base_cfg)
    if args.command == "ask":
        return _ask(args, base_cfg)
    if args.command == "report":
        return _report(args)
    parser.print_help()
    return 0


def _run(args: Any, base_cfg: AppConfig) -> int:
    cfg = _apply_overrides(base_cfg, args)
    out_dir = _resolve_arg(args, "out", cfg.run.out_dir)
    if not out_dir:
        out_dir = f"./runs/{cfg.run.seed}"
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    manager = RoundManager(cfg, str(out), _resolve_arg(args, "resume", None))
    manager.run()
    return 0


def _ask(args: Any, base_cfg: AppConfig) -> int:
    cfg = _apply_overrides(base_cfg, args)
    session = KimiSession(cfg.kemi_under_test)
    turn = session.ask(args.question)
    judge = judge_evaluate(args.question, turn.answer, mode=_resolve_arg(args, "judge", cfg.judge.mode))
    payload = {
        "timestamp": now_iso(),
        "question": {"text": args.question},
        "kimi": {
            "cmd": cfg.kemi_under_test.cmd,
            "session_id": session.session_id,
            "restart_count": session.restart_count,
            "answer": turn.answer,
            "raw_stdout": turn.raw_stdout,
            "latency_ms": turn.latency_ms,
            "end_detection": turn.end_detection.__dict__,
        },
        "judge": {
            "mode": _resolve_arg(args, "judge", cfg.judge.mode),
            "verdict": judge.verdict,
            "confidence": judge.confidence,
            "rationale": judge.rationale,
            "error_tags": judge.error_tags,
            "claims": judge.claims,
            "evidence": judge.evidence,
        },
    }
    out_dir = _resolve_arg(args, "out", None)
    if out_dir:
        run_dir = Path(out_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        store = RunStore(str(run_dir), run_dir.name)
        store.append_round(payload)
    print(f"question: {payload['question']['text']}")
    print(f"answer: {payload['kimi']['answer']}")
    print(f"judge: {payload['judge']['verdict']} ({payload['judge']['confidence']:.2f})")
    print(f"rationale: {payload['judge']['rationale']}")
    print(f"end_detection: {payload['kimi']['end_detection']}")
    return 0


def _report(args: Any) -> int:
    stats = read_stats(_resolve_arg(args, "run_dir", ""))
    if _resolve_arg(args, "json", False):
        print_json(stats)
    else:
        print(to_markdown(stats))
    return 0
