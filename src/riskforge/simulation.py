"""Deterministic correlated GBM and Student-t simulation with fixed-edge chunk summaries."""

from __future__ import annotations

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
    tickers: tuple[str, ...] | None = None
    mean_returns: np.ndarray | None = None

    def __post_init__(self) -> None:
        n = len(self.values)
        if self.tickers is None:
            object.__setattr__(self, "tickers", tuple(f"ASSET_{i + 1}" for i in range(n)))
        else:
            object.__setattr__(self, "tickers", tuple(self.tickers))
        if self.mean_returns is None:
            object.__setattr__(self, "mean_returns", np.zeros(n, dtype=float))
        else:
            object.__setattr__(self, "mean_returns", np.asarray(self.mean_returns, dtype=float))

    @property
    def value(self) -> float:
        return float(np.sum(self.values))

    @property
    def approximate_annual_volatility(self) -> float:
        cov = np.outer(self.volatilities, self.volatilities) * self.correlation
        var = float(self.weights @ cov @ self.weights)
        return float(np.sqrt(max(var, 1e-8)))

    def to_dict(self) -> dict:
        return {
            "tickers": list(self.tickers or ()),
            "weights": np.asarray(self.weights, dtype=float).tolist(),
            "values": np.asarray(self.values, dtype=float).tolist(),
            "volatilities": np.asarray(self.volatilities, dtype=float).tolist(),
            "correlation": np.asarray(self.correlation, dtype=float).tolist(),
            "mean_returns": np.asarray(self.mean_returns, dtype=float).tolist(),
            "horizon_days": int(self.horizon_days),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Portfolio:
        return cls(
            tickers=tuple(data["tickers"]) if data.get("tickers") else None,
            weights=np.asarray(data["weights"], dtype=float),
            values=np.asarray(data["values"], dtype=float),
            volatilities=np.asarray(data["volatilities"], dtype=float),
            correlation=np.asarray(data["correlation"], dtype=float),
            mean_returns=np.asarray(data["mean_returns"], dtype=float) if data.get("mean_returns") else None,
            horizon_days=int(data.get("horizon_days", 10)),
        )


def chunk_count(paths: int, chunk_paths: int) -> int:
    if paths < 1 or chunk_paths < 1:
        raise ValueError("paths and chunk_paths must be positive")
    return ceil(paths / chunk_paths)


def default_portfolio(horizon_days: int = 10) -> Portfolio:
    values = np.array([400_000.0, 350_000.0, 250_000.0])
    return Portfolio(
        tickers=("AAPL", "MSFT", "JPM"),
        weights=values / values.sum(),
        values=values,
        volatilities=np.array([0.18, 0.22, 0.30]),
        mean_returns=np.array([0.08, 0.09, 0.07]),
        correlation=np.array([[1.0, 0.35, 0.15], [0.35, 1.0, 0.40], [0.15, 0.40, 1.0]]),
        horizon_days=horizon_days,
    )


def _simulate_asset_pnl(
    portfolio: Portfolio,
    paths: int,
    seed: int | np.random.SeedSequence,
    model: str = "gbm",
    student_df: int = 5,
) -> np.ndarray:
    if paths < 1:
        raise ValueError("paths must be positive")
    if model not in ("gbm", "student_t"):
        raise ValueError(f"Unsupported model '{model}'; choose 'gbm' or 'student_t'")
    if model == "student_t" and student_df <= 2:
        raise ValueError("student_df must be greater than 2 for finite variance")

    rng = np.random.default_rng(seed)
    chol = np.linalg.cholesky(portfolio.correlation)
    n_assets = len(portfolio.values)
    z = rng.standard_normal((paths, n_assets))
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        normals = z @ chol.T

    if model == "student_t":
        chi2 = rng.chisquare(student_df, size=(paths, 1))
        scale = np.sqrt((student_df - 2.0) / student_df)
        shocks = (normals / np.sqrt(chi2 / student_df)) * scale
    else:
        shocks = normals

    dt = portfolio.horizon_days / 252.0
    means = portfolio.mean_returns if portfolio.mean_returns is not None else np.zeros(n_assets)
    returns = np.exp((means - 0.5 * portfolio.volatilities**2) * dt + portfolio.volatilities * np.sqrt(dt) * shocks) - 1.0
    return returns * portfolio.values


def simulate_losses(
    portfolio: Portfolio,
    paths: int,
    seed: int | np.random.SeedSequence,
    model: str = "gbm",
    student_df: int = 5,
) -> np.ndarray:
    asset_pnl = _simulate_asset_pnl(portfolio, paths, seed, model=model, student_df=student_df)
    return -asset_pnl.sum(axis=1)


def edges_for(
    portfolio_value: float,
    bins: int = 200,
    volatility: float | None = None,
    horizon_days: int = 10,
) -> np.ndarray:
    dt = max(horizon_days, 1) / 252.0
    if volatility is not None:
        spread = max(portfolio_value * 0.30, portfolio_value * volatility * np.sqrt(dt) * 8.0, 1.0)
    else:
        spread = max(portfolio_value * 0.35, 1.0)
    return np.linspace(-spread, spread, bins + 1)


def simulate_chunk(
    portfolio: Portfolio,
    start: int,
    count: int,
    seed: int,
    edges: np.ndarray,
    chunk_index: int | None = None,
    model: str = "gbm",
    student_df: int = 5,
) -> dict:
    """Simulate a virtual chunk; ``chunk_index`` (or ``start``) selects its deterministic stream."""
    index = start // max(count, 1) if chunk_index is None else chunk_index
    child_seed = np.random.SeedSequence(seed).spawn(index + 1)[index]
    asset_pnl = _simulate_asset_pnl(portfolio, count, child_seed, model=model, student_df=student_df)
    losses = -asset_pnl.sum(axis=1)

    bins = len(edges) - 1
    underflow_mask = losses < edges[0]
    overflow_mask = losses > edges[-1]
    in_range_mask = ~(underflow_mask | overflow_mask)

    in_range_losses = losses[in_range_mask]
    bin_indices = np.searchsorted(edges, in_range_losses, side="right") - 1
    bin_indices = np.clip(bin_indices, 0, bins - 1)

    histogram = np.bincount(bin_indices, minlength=bins)
    bin_loss_sums = np.bincount(bin_indices, weights=in_range_losses, minlength=bins)
    asset_loss_sums = (-asset_pnl).sum(axis=0)

    return {
        "chunk_index": int(index),
        "histogram": histogram.astype(int).tolist(),
        "bin_loss_sums": bin_loss_sums.astype(float).tolist(),
        "underflow_count": int(underflow_mask.sum()),
        "underflow_sum": float(losses[underflow_mask].sum()),
        "overflow_count": int(overflow_mask.sum()),
        "overflow_sum": float(losses[overflow_mask].sum()),
        "count": int(count),
        "sum": float(losses.sum()),
        "sum_sq": float(np.square(losses).sum()),
        "asset_loss_sums": asset_loss_sums.astype(float).tolist(),
    }
