from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone


ANSI_CLEANER = re.compile(r"\x1B\[[0-9;?]*[0-9A-Za-z@-~]")
CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def normalize_for_dedup(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"\s+", " ", text)
    text = "".join(ch for ch in text if ch.isalnum() or ch.isspace())
    return text


def strip_control_and_ansi(raw: str) -> str:
    text = ANSI_CLEANER.sub("", raw)
    text = CTRL_CHAR_RE.sub("", text)
    return text.replace("\r", "")


def sha1_hex(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()
