"""Adaptive wave stopping based on bootstrap confidence intervals."""

from __future__ import annotations

import numpy as np


def confidence_interval(
    values: list[float],
    confidence: float = 0.95,
    samples: int = 400,
    seed: int = 42,
) -> tuple[float, float]:
    if len(values) < 2:
        return (float(values[0]), float(values[0])) if values else (0.0, 0.0)
    rng = np.random.default_rng(seed)
    observations = np.asarray(values, dtype=float)
    draws = rng.choice(observations, size=(samples, observations.size), replace=True).mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    return float(np.quantile(draws, alpha)), float(np.quantile(draws, 1.0 - alpha))


def should_stop(
    chunk_var95: list[float],
    target_ci_pct: float,
    portfolio_value: float,
    ci_bounds: tuple[float, float] | None = None,
) -> tuple[bool, float]:
    """Return `(stop, width_pct)` using either merged histogram CI bounds or chunk-level bootstrap."""
    if ci_bounds is not None:
        low, high = ci_bounds
    else:
        if len(chunk_var95) < 2:
            return False, 100.0
        low, high = confidence_interval(chunk_var95)
    width_pct = 100.0 * (high - low) / max(portfolio_value, 1.0)
    return width_pct <= target_ci_pct, width_pct
