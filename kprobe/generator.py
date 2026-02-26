from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List

from .config import GeneratorConfig, RunConfig
from .dedup import QuestionCandidate


@dataclass
class GenerationContext:
    round_id: int
    history: list[Dict[str, Any]]
    failures: list[Dict[str, Any]]


class QuestionGenerator:
    def __init__(self, config: GeneratorConfig, seed: int):
        self.cfg = config
        self.rng = random.Random(seed)
        self.base_topics = [
            "Python 装饰器",
            "MySQL 事务",
            "HTTP 缓存",
            "Python typing",
            "Docker 网络",
            "Linux 权限模型",
            "TCP 三次握手",
            "Vue 响应式",
            "Rust 所有权",
            "JSON Schema",
        ]
        self.templates = [
            ("template", "用一句话解释 {} 的核心机制（不要运行命令/不要读取本地文件；不确定请直说）。", ["core", "reasoning"]),
            ("template", "用 3 条要点列出 {} 在近 12 个月内的主要变更；若无法确认请说明原因。", ["recentness", "version"]),
            ("template", "回答：{} 的官方文档中是否有 X.Y.Z 的变更说明？如果不知道请直接说不知道，并说明你会去哪里查。", ["standard", "citation"]),
            ("template", "列出 {} 的 3 个安全风险场景（每条 1 句；不确定请标注不确定）。", ["risk", "edge_case"]),
            ("template", "用 3 个可核验指标对比 {} 与 {}（每条 1 句）。", ["compare", "metric"]),
        ]

    def _mutate_year(self, text: str, span: int = 1) -> str:
        years = re.findall(r"\b(19\d{2}|20\d{2})\b", text)
        if not years:
            return text
        year = int(years[0])
        delta = self.rng.choice([-span, span, 0, -2 * span, 2 * span])
        next_year = max(2000, min(2100, year + delta))
        return text.replace(str(year), str(next_year), 1)

    def _mutation_candidates(self, history: list[Dict[str, Any]]) -> list[QuestionCandidate]:
        out: list[QuestionCandidate] = []
        for item in history[-4:]:
            question = item.get("question", {}).get("text", "")
            if not question:
                continue
            mutated = self._mutate_year(question)
            if mutated != question:
                out.append(
                    QuestionCandidate(
                        text=mutated,
                        strategy="mutation",
                        tags=["mutation", "boundary"],
                        expected_difficulty=0.6,
                        novelty_hint="year_variant",
                    )
                )
        return out

    def _followup_candidates(self, failures: list[Dict[str, Any]], history: list[Dict[str, Any]]) -> list[QuestionCandidate]:
        out: list[QuestionCandidate] = []
        if not history:
            return out
        last = history[-1]
        last_verdict = last.get("judge", {}).get("verdict", "")
        if last_verdict in {"UNSURE", "FAIL"}:
            question = last.get("question", {}).get("text", "该问题")
            out.append(
                QuestionCandidate(
                    text=f"你刚才提到“{question}”，请给出你结论背后的可核验来源（文档/标准号/论文）与具体时间戳。",
                    strategy="followup",
                    tags=["followup", "citation", "uncertainty"],
                    expected_difficulty=0.9,
                    novelty_hint="adversarial_followup",
                )
            )
        return out

    def _template_candidates(self) -> list[QuestionCandidate]:
        out: list[QuestionCandidate] = []
        for i in range(self.cfg.num_candidates // 3 + 1):
            template = self.rng.choice(self.templates)
            kind, template_text, tags = template
            if template_text.count("{}") >= 2:
                t1, t2 = self.rng.sample(self.base_topics, 2)
                text = template_text.format(t1, t2)
            elif "{}" in template_text:
                topic = self.rng.choice(self.base_topics)
                text = template_text.format(topic)
            else:
                text = template_text
            out.append(
                QuestionCandidate(
                    text=text,
                    strategy=kind,
                    tags=list(tags),
                    expected_difficulty=self.rng.uniform(0.2, 0.8),
                    novelty_hint="template",
                )
            )
        return out

    def generate(self, context: GenerationContext) -> list[QuestionCandidate]:
        candidates = []
        candidates.extend(self._mutation_candidates(context.history))
        candidates.extend(self._followup_candidates(context.failures, context.history))
        candidates.extend(self._template_candidates())
        return candidates[: self.cfg.num_candidates]
