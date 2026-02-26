from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict

import yaml


@dataclass
class KimiUnderTestConfig:
    cmd: str = "kimi"
    use_pty: bool = False
    prompt_regex: str = r"(?m)^\\s*(> |kimi>)"
    silence_ms: int = 600
    hard_timeout_s: int = 30
    max_restarts: int = 3


@dataclass
class KgConfig:
    enabled: bool = False


@dataclass
class RunConfig:
    rounds: int = 200
    seed: int = 1234
    out_dir: str = "./runs/auto"


@dataclass
class GeneratorConfig:
    num_candidates: int = 20
    mutation_weight: float = 0.4
    followup_weight: float = 0.2
    template_weight: float = 0.4
    kg_weight: float = 0.0


@dataclass
class DedupConfig:
    lexical_enabled: bool = True
    lexical_threshold: float = 0.9
    embedding_enabled: bool = False
    embedding_provider: str = "local"
    embedding_model: str = "bge-small-zh-v1.5"
    strong_dup_threshold: float = 0.88
    weak_dup_threshold: float = 0.80


@dataclass
class JudgeConfig:
    mode: str = "hybrid"
    rules_enabled: bool = True
    llm_enabled: bool = False
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.0-flash"


@dataclass
class AppConfig:
    kemi_under_test: KimiUnderTestConfig = field(default_factory=KimiUnderTestConfig)
    run: RunConfig = field(default_factory=RunConfig)
    generator: GeneratorConfig = field(default_factory=GeneratorConfig)
    dedup: DedupConfig = field(default_factory=DedupConfig)
    judge: JudgeConfig = field(default_factory=JudgeConfig)
    kg: KgConfig = field(default_factory=KgConfig)


def _safe_get(mapping: Dict[str, Any], key: str, default: Any) -> Any:
    if isinstance(mapping, dict) and key in mapping:
        return mapping[key]
    return default


def merge_config(raw: Dict[str, Any] | None) -> AppConfig:
    raw = raw or {}
    config = AppConfig()
    kui = _safe_get(raw, "kemi_under_test", _safe_get(raw, "kimi_under_test", {}))
    run = _safe_get(raw, "run", {})
    generator = _safe_get(raw, "generator", {})
    dedup = _safe_get(raw, "dedup", {})
    judge = _safe_get(raw, "judge", {})
    kg = _safe_get(raw, "kg", {})

    config.kemi_under_test = KimiUnderTestConfig(
        cmd=str(_safe_get(kui, "cmd", config.kemi_under_test.cmd)),
        use_pty=bool(_safe_get(kui, "use_pty", config.kemi_under_test.use_pty)),
        prompt_regex=str(_safe_get(kui, "prompt_regex", config.kemi_under_test.prompt_regex)),
        silence_ms=int(_safe_get(kui, "silence_ms", config.kemi_under_test.silence_ms)),
        hard_timeout_s=int(_safe_get(kui, "hard_timeout_s", config.kemi_under_test.hard_timeout_s)),
        max_restarts=int(_safe_get(kui, "max_restarts", config.kemi_under_test.max_restarts)),
    )

    config.run = RunConfig(
        rounds=int(_safe_get(run, "rounds", config.run.rounds)),
        seed=int(_safe_get(run, "seed", config.run.seed)),
        out_dir=str(_safe_get(run, "out_dir", config.run.out_dir)),
    )

    config.generator = GeneratorConfig(
        num_candidates=int(_safe_get(generator, "num_candidates", config.generator.num_candidates)),
        mutation_weight=float(_safe_get(_safe_get(generator, "strategies", {}).get("mutation", {}), "weight", config.generator.mutation_weight)),
        followup_weight=float(_safe_get(_safe_get(generator, "strategies", {}).get("followup", {}), "weight", config.generator.followup_weight)),
        template_weight=float(_safe_get(_safe_get(generator, "strategies", {}).get("template", {}), "weight", config.generator.template_weight)),
        kg_weight=float(_safe_get(_safe_get(generator, "strategies", {}).get("kg", {}), "weight", config.generator.kg_weight)),
    )

    config.dedup = DedupConfig(
        lexical_enabled=bool(_safe_get(dedup, "lexical", {}).get("enabled", config.dedup.lexical_enabled)),
        lexical_threshold=float(_safe_get(dedup, "lexical", {}).get("threshold", config.dedup.lexical_threshold)),
        embedding_enabled=bool(_safe_get(dedup, "embedding", {}).get("enabled", config.dedup.embedding_enabled)),
        embedding_provider=str(_safe_get(dedup, "embedding", {}).get("provider", config.dedup.embedding_provider)),
        embedding_model=str(_safe_get(dedup, "embedding", {}).get("model", config.dedup.embedding_model)),
        strong_dup_threshold=float(_safe_get(dedup, "embedding", {}).get("strong_dup_threshold", config.dedup.strong_dup_threshold)),
        weak_dup_threshold=float(_safe_get(dedup, "embedding", {}).get("weak_dup_threshold", config.dedup.weak_dup_threshold)),
    )

    config.judge = JudgeConfig(
        mode=str(_safe_get(judge, "mode", config.judge.mode)),
        rules_enabled=bool(_safe_get(judge, "rules", {}).get("enabled", config.judge.rules_enabled)),
        llm_enabled=bool(_safe_get(judge, "llm", {}).get("enabled", config.judge.llm_enabled)),
        llm_provider=str(_safe_get(judge, "llm", {}).get("provider", config.judge.llm_provider)),
        llm_model=str(_safe_get(judge, "llm", {}).get("model", config.judge.llm_model)),
    )

    config.kg = KgConfig(
        enabled=bool(_safe_get(kg, "enabled", config.kg.enabled)),
    )

    return config


def load_config(path: str | None) -> AppConfig:
    if not path:
        return AppConfig()
    cfg_path = Path(path)
    if not cfg_path.exists():
        return AppConfig()
    with cfg_path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return merge_config(raw)


def dump_config(config: AppConfig) -> Dict[str, Any]:
    return {
        "kemi_under_test": {
            "cmd": config.kemi_under_test.cmd,
            "use_pty": config.kemi_under_test.use_pty,
            "prompt_regex": config.kemi_under_test.prompt_regex,
            "silence_ms": config.kemi_under_test.silence_ms,
            "hard_timeout_s": config.kemi_under_test.hard_timeout_s,
            "max_restarts": config.kemi_under_test.max_restarts,
        },
        "run": {
            "rounds": config.run.rounds,
            "seed": config.run.seed,
            "out_dir": config.run.out_dir,
        },
        "generator": {
            "num_candidates": config.generator.num_candidates,
            "strategies": {
                "mutation": {"weight": config.generator.mutation_weight},
                "followup": {"weight": config.generator.followup_weight},
                "template": {"weight": config.generator.template_weight},
                "kg": {"weight": config.generator.kg_weight},
            },
        },
        "dedup": {
            "lexical": {
                "enabled": config.dedup.lexical_enabled,
                "threshold": config.dedup.lexical_threshold,
            },
            "embedding": {
                "enabled": config.dedup.embedding_enabled,
                "provider": config.dedup.embedding_provider,
                "model": config.dedup.embedding_model,
                "strong_dup_threshold": config.dedup.strong_dup_threshold,
                "weak_dup_threshold": config.dedup.weak_dup_threshold,
            },
        },
        "judge": {
            "mode": config.judge.mode,
            "rules": {"enabled": config.judge.rules_enabled},
            "llm": {
                "enabled": config.judge.llm_enabled,
                "provider": config.judge.llm_provider,
                "model": config.judge.llm_model,
            },
        },
        "kg": {
            "enabled": config.kg.enabled,
        },
    }
