from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field
from typing import List, Sequence

from .config import DedupConfig
from .utils import normalize_for_dedup


_PUNCT_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def _char_ngrams(text: str, n: int = 3) -> set[str]:
    norm = normalize_for_dedup(text)
    cleaned = _PUNCT_RE.sub("", norm)
    if len(cleaned) <= n:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + n] for i in range(len(cleaned) - n + 1)}


def lexical_similarity(a: str, b: str) -> float:
    s1 = _char_ngrams(a)
    s2 = _char_ngrams(b)
    if not s1 and not s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    inter = len(s1 & s2)
    union = len(s1 | s2)
    return inter / union if union else 1.0


def local_embedding(text: str) -> List[float]:
    vec = [0.0] * 64
    norm = normalize_for_dedup(text)
    for idx, ch in enumerate(norm):
        vec[(ord(ch) + idx) % 64] += 1.0
    norm_len = math.sqrt(sum(v * v for v in vec))
    if norm_len == 0:
        return vec
    return [v / norm_len for v in vec]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


@dataclass
class QuestionCandidate:
    text: str
    strategy: str
    tags: list[str] = field(default_factory=list)
    expected_difficulty: float = 0.0
    novelty_hint: str = ""
    novelty_score: float = 1.0
    risk_estimate: float = 0.0
    score: float = 0.0


class Deduplicator:
    def __init__(self, cfg: DedupConfig, seed: int):
        self.cfg = cfg
        self.rng = random.Random(seed)

    def _max_similarity(self, text: str, history: Sequence[str]) -> float:
        if not history:
            return 0.0
        max_sim = 0.0
        for item in history:
            sim = lexical_similarity(text, item)
            if self.cfg.embedding_enabled:
                emb = cosine(local_embedding(text), local_embedding(item))
                sim = max(sim, emb)
            if sim > max_sim:
                max_sim = sim
        return max_sim

    def deduplicate(self, candidates: list[QuestionCandidate], history: list[str]) -> list[QuestionCandidate]:
        unique: list[QuestionCandidate] = []
        seen_texts: list[str] = [normalize_for_dedup(h) for h in history]
        for c in candidates:
            sim = self._max_similarity(c.text, seen_texts)
            c.novelty_score = 1.0 - sim
            weak_dup = sim >= self.cfg.weak_dup_threshold
            strong_dup = sim >= self.cfg.strong_dup_threshold
            if self.cfg.lexical_enabled and strong_dup:
                continue
            if weak_dup:
                c.risk_estimate *= 0.7
            unique.append(c)
            seen_texts.append(normalize_for_dedup(c.text))
        return unique
