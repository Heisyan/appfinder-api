"""Runtime configuration, read from environment variables (FR-07)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    alpha: float
    k1: float
    b: float
    name_weight: float
    index_path: Path
    rate_limit_per_min: int
    api_key: str | None
    cache_size: int


def load_settings() -> Settings:
    alpha = _float("ALPHA", 0.8)
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("ALPHA must be between 0 and 1")
    return Settings(
        alpha=alpha,
        k1=_float("BM25_K1", 1.2),
        b=_float("BM25_B", 0.75),
        name_weight=_float("NAME_WEIGHT", 2.0),
        index_path=Path(os.getenv("INDEX_PATH") or ROOT / "artifacts" / "index.pkl.gz"),
        rate_limit_per_min=_int("RATE_LIMIT_PER_MIN", 30),
        api_key=os.getenv("API_KEY") or None,
        cache_size=_int("QUERY_CACHE_SIZE", 512),
    )
