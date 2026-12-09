"""Deterministic correlated GBM simulation and fixed-edge chunk summaries."""

from dataclasses import dataclass
from math import ceil

import numpy as np


@dataclass(frozen=True)
class Portfolio:
    weights: np.ndarray
    values: np.ndarray
    volatilities: np.ndarray
    correlation: np.ndarray
    horizon_days: int = 10

    @property
    def value(self) -> float:
        return float(np.sum(self.values))


def chunk_count(paths: int, chunk_paths: int) -> int:
    if paths < 1 or chunk_paths < 1:
        raise ValueError("paths and chunk_paths must be positive")
    return ceil(paths / chunk_paths)


def default_portfolio() -> Portfolio:
    values = np.array([400_000.0, 350_000.0, 250_000.0])
    return Portfolio(
        weights=values / values.sum(),
        values=values,
        volatilities=np.array([0.18, 0.22, 0.30]),
        correlation=np.array([[1.0, 0.35, 0.15], [0.35, 1.0, 0.40], [0.15, 0.40, 1.0]]),
    )


def simulate_losses(portfolio: Portfolio, paths: int, seed: int) -> np.ndarray:
    if paths < 1:
        raise ValueError("paths must be positive")
    rng = np.random.default_rng(seed)
    chol = np.linalg.cholesky(portfolio.correlation)
    normals = rng.standard_normal((paths, len(portfolio.values))) @ chol.T
    dt = portfolio.horizon_days / 252.0
    returns = np.exp((-0.5 * portfolio.volatilities**2) * dt + portfolio.volatilities * np.sqrt(dt) * normals) - 1
    pnl = returns @ portfolio.values
    return -pnl


def edges_for(portfolio_value: float, bins: int = 100) -> np.ndarray:
    spread = max(portfolio_value * 0.25, 1.0)
    return np.linspace(-spread, spread, bins + 1)


def simulate_chunk(portfolio: Portfolio, start: int, count: int, seed: int, edges: np.ndarray, chunk_index: int | None = None) -> dict:
    """Simulate a virtual chunk; ``start`` identifies its stable random stream."""
    index = start // max(count, 1) if chunk_index is None else chunk_index
    child_seed = np.random.SeedSequence(seed).spawn(index + 1)[index]
    losses = simulate_losses(portfolio, count, child_seed)
    histogram, _ = np.histogram(losses, bins=edges)
    return {"histogram": histogram.astype(int).tolist(), "count": count, "sum": float(losses.sum()), "sum_sq": float(np.square(losses).sum())}

