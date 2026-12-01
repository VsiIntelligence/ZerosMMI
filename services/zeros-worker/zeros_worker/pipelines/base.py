"""Shared pieces for the pipelines: parameter validation and the critic loop that implements the quality gate (spec part 2.6)."""
from __future__ import annotations

from typing import Any, Callable


class BadParams(ValueError):
    """A client error: the server answers 400 with this message."""


def need_str(p: dict, key: str, max_len: int = 2000, required: bool = True, default: str = "") -> str:
    v = p.get(key, default)
    if v is None or v == "":
        if required:
            raise BadParams(f"{key} is required")
        return default
    if not isinstance(v, str):
        raise BadParams(f"{key} must be text")
    if len(v) > max_len:
        raise BadParams(f"{key} is longer than {max_len} characters")
    return v.strip()


def num(p: dict, key: str, lo: float, hi: float, default: float | None = None) -> float | None:
    v = p.get(key, default)
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise BadParams(f"{key} must be a number") from None
    if not (lo <= f <= hi):
        raise BadParams(f"{key} must be between {lo} and {hi}")
    return f


def one_of(p: dict, key: str, allowed: tuple[str, ...], default: str) -> str:
    v = str(p.get(key, default)).lower()
    if v not in allowed:
        raise BadParams(f"{key} must be one of {', '.join(allowed)}")
    return v


def critic_loop(generate: Callable[[int], Any], critique: Callable[[Any], dict], revise_seed: Callable[[int], int], max_rounds: int = 3) -> tuple[Any, dict, list[dict]]:
    """Generate, critique, regenerate with a new seed until the critic passes or the rounds run out. Returns (best, its critique, history).
    The history says what failed each round, so a delivered 'draft' can state exactly what it could not satisfy."""
    history, best, best_c, seed = [], None, None, 0
    for r in range(1, max_rounds + 1):
        out = generate(seed)
        c = critique(out)
        history.append({"round": r, "seed": seed, "score": c.get("score"), "failed": c.get("failed", [])})
        if best is None or c.get("score", 0) > best_c.get("score", 0):
            best, best_c = out, c
        if c.get("passes"):
            break
        seed = revise_seed(seed)
    return best, best_c, history
