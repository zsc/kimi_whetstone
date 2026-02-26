from __future__ import annotations

import json
import yaml
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import AppConfig, dump_config


class RunStore:
    def __init__(self, root: str, run_id: str):
        self.run_id = run_id
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.rounds_path = self.root / "rounds.jsonl"
        self.failures_path = self.root / "failures.jsonl"
        self.report_path = self.root / "report.md"
        self.config_path = self.root / "config_resolved.yaml"

    def write_config(self, config: AppConfig) -> None:
        self.config_path.write_text(
            yaml.safe_dump(dump_config(config), allow_unicode=True),
            encoding="utf-8",
        )

    def append_round(self, payload: Dict[str, Any]) -> None:
        with self.rounds_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def append_failure(self, payload: Dict[str, Any]) -> None:
        with self.failures_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def load_rounds(self) -> List[Dict[str, Any]]:
        if not self.rounds_path.exists():
            return []
        out = []
        for line in self.rounds_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            out.append(json.loads(line))
        return out

    def write_report(self, content: str) -> None:
        self.report_path.write_text(content, encoding="utf-8")
