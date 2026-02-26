from __future__ import annotations

import random
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import AppConfig
from .dedup import Deduplicator, QuestionCandidate
from .generator import GenerationContext, QuestionGenerator
from .judge import evaluate as judge_evaluate
from .session import KimiSession
from .storage import RunStore
from .utils import now_iso


class RoundManager:
    def __init__(self, cfg: AppConfig, out_dir: str, resume: Optional[str] = None):
        self.cfg = cfg
        self.run_id = Path(out_dir).name
        self.store = RunStore(out_dir, self.run_id)
        self.store.write_config(cfg)
        self.session = KimiSession(cfg.kemi_under_test)
        self.generator = QuestionGenerator(cfg.generator, cfg.run.seed)
        self.deduplicator = Deduplicator(cfg.dedup, cfg.run.seed)
        self.state = {
            "rounds": [],
            "failures": [],
            "history": [],
        }
        self.seed = cfg.run.seed
        self.rng = random.Random(cfg.run.seed)
        if resume:
            self._resume(resume)

    def _resume(self, resume_dir: str) -> None:
        resumed = RunStore(resume_dir, Path(resume_dir).name)
        self.state["rounds"] = resumed.load_rounds()
        for round_item in self.state["rounds"]:
            if round_item.get("judge", {}).get("verdict") == "FAIL":
                self.state["failures"].append(round_item)
            self.state["history"].append(
                {
                    "question": round_item.get("question", {}),
                    "judge": round_item.get("judge", {}),
                }
            )

    def _history_summary(self, window: int = 8) -> str:
        if not self.state["rounds"]:
            return "no history yet"
        last = self.state["rounds"][-window:]
        fail = sum(1 for r in last if r.get("judge", {}).get("verdict") == "FAIL")
        return f"{len(last)} rounds in context, recent_fail_ratio={fail / max(1, len(last)):.2f}"

    def _select_question(self, candidates: list[QuestionCandidate]) -> QuestionCandidate:
        if not candidates:
            raise RuntimeError("no candidates")
        scored: list[QuestionCandidate] = []
        for c in candidates:
            novelty = c.novelty_score
            coverage_gap = 1.0
            risk = c.risk_estimate
            score = 0.5 * novelty + 0.3 * coverage_gap + 0.2 * risk
            c.score = score
            scored.append(c)
        scored.sort(key=lambda it: it.score, reverse=True)
        return scored[0]

    def run(self) -> List[Dict[str, Any]]:
        target_rounds = self.cfg.run.rounds
        for round_index in range(len(self.state["rounds"]) + 1, target_rounds + 1):
            context = GenerationContext(
                round_id=round_index,
                history=self.state["history"][-20:],
                failures=self.state["failures"][-20:],
            )
            generated = self.generator.generate(context)
            history_questions = [h.get("question", {}).get("text", "") for h in self.state["history"]]
            unique = self.deduplicator.deduplicate(generated, history_questions)
            if not unique:
                unique = generated[:1]

            selected = self._select_question(unique)
            judgment_payload: Dict[str, Any]
            try:
                turn = self.session.ask(selected.text)
                judgement_obj = judge_evaluate(selected.text, turn.answer, mode=self.cfg.judge.mode)
                judgment_payload = {
                    "mode": self.cfg.judge.mode,
                    "verdict": judgement_obj.verdict,
                    "confidence": judgement_obj.confidence,
                    "rationale": judgement_obj.rationale,
                    "error_tags": judgement_obj.error_tags,
                    "claims": judgement_obj.claims,
                    "evidence": judgement_obj.evidence,
                }
            except Exception as exc:
                turn = None
                judgment_payload = {
                    "mode": self.cfg.judge.mode,
                    "verdict": "UNSURE",
                    "confidence": 0.4,
                    "rationale": f"ask failed: {exc}",
                    "error_tags": ["session_failure"],
                    "claims": [],
                    "evidence": [{"type": "session", "detail": str(exc)}],
                }

            record: Dict[str, Any] = {
                "run_id": self.run_id,
                "round_id": round_index,
                "timestamp": now_iso(),
                "question": {
                    "text": selected.text,
                    "strategy": selected.strategy,
                    "tags": selected.tags,
                    "novelty_score": selected.novelty_score,
                },
                "kimi": {
                    "cmd": self.cfg.kemi_under_test.cmd,
                    "session_id": self.session.session_id,
                    "restart_count": self.session.restart_count,
                    "raw_stdout": turn.raw_stdout if turn is not None else "",
                    "answer": turn.answer.strip() if turn is not None else "",
                    "latency_ms": turn.latency_ms if turn is not None else None,
                    "end_detection": {
                        "mode": turn.end_detection.mode if turn is not None else "silence_timeout",
                        "matched": turn.end_detection.matched if turn is not None else False,
                    },
                },
                "judge": judgment_payload,
                "context": {
                    "history_window": 8,
                    "summary": self._history_summary(8),
                },
            }
            self.store.append_round(record)
            self.state["rounds"].append(record)
            self.state["history"].append({"question": record["question"], "judge": record["judge"]})
            if record["judge"]["verdict"] == "FAIL":
                self.store.append_failure(record)
                self.state["failures"].append(record)
        self._finalize_report()
        return self.state["rounds"]

    def _finalize_report(self) -> None:
        rounds = self.state["rounds"]
        total = len(rounds)
        if total == 0:
            return
        verdicts = [r.get("judge", {}).get("verdict") for r in rounds]
        pass_count = verdicts.count("PASS")
        fail_count = verdicts.count("FAIL")
        unsure_count = verdicts.count("UNSURE")
        fails = [r for r in rounds if r.get("judge", {}).get("verdict") == "FAIL"]
        avg_novelty = statistics.mean((r.get("question", {}).get("novelty_score", 0.0) for r in rounds))
        report = [
            "# kprobe run report",
            f"- run_id: {self.run_id}",
            f"- rounds: {total}",
            f"- pass: {pass_count}",
            f"- fail: {fail_count}",
            f"- unsure: {unsure_count}",
            f"- fail_rate: {fail_count / total:.3f}",
            f"- avg_novelty: {avg_novelty:.3f}",
            "",
            "## Failures",
        ]
        for item in fails[:20]:
            q = item.get("question", {}).get("text", "")
            r = item.get("judge", {}).get("rationale", "")
            report.append(f"- `{item['round_id']}` {q} :: {r}")
        self.store.write_report("\n".join(report))
