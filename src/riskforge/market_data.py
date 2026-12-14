"""Portfolio and historical price CSV parsing, covariance estimation, and sample datasets."""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
import pandas as pd

from riskforge.simulation import Portfolio

DEFAULT_TICKERS = ("AAPL", "MSFT", "JPM", "XOM", "GLD")
DEFAULT_AMOUNTS = np.array([300_000.0, 250_000.0, 200_000.0, 150_000.0, 100_000.0])
DEFAULT_MEANS = np.array([0.11, 0.12, 0.08, 0.07, 0.05])
DEFAULT_VOLS = np.array([0.24, 0.22, 0.26, 0.28, 0.16])
DEFAULT_CORR = np.array(
    [
        [1.00, 0.68, 0.42, 0.25, 0.08],
        [0.68, 1.00, 0.40, 0.22, 0.10],
        [0.42, 0.40, 1.00, 0.45, 0.05],
        [0.25, 0.22, 0.45, 1.00, 0.12],
        [0.08, 0.10, 0.05, 0.12, 1.00],
    ]
)


@dataclass(frozen=True)
class MarketSummary:
    tickers: tuple[str, ...]
    mean_returns: np.ndarray
    volatilities: np.ndarray
    correlation: np.ndarray
    observations: int


def sample_portfolio_items() -> list[dict]:
    return [
        {"ticker": ticker, "amount": float(amount)}
        for ticker, amount in zip(DEFAULT_TICKERS, DEFAULT_AMOUNTS, strict=True)
    ]


def sample_portfolio_csv() -> str:
    lines = ["ticker,amount"]
    for item in sample_portfolio_items():
        lines.append(f"{item['ticker']},{int(item['amount'])}")
    return "\n".join(lines) + "\n"


def sample_prices_csv(days: int = 252, seed: int = 101) -> str:
    """Generate a deterministic 252-day historical price CSV for the default tickers."""
    rng = np.random.default_rng(seed)
    chol = np.linalg.cholesky(DEFAULT_CORR)
    dt = 1.0 / 252.0
    shocks = rng.standard_normal((days, len(DEFAULT_TICKERS))) @ chol.T
    daily_returns = (DEFAULT_MEANS - 0.5 * DEFAULT_VOLS**2) * dt + DEFAULT_VOLS * np.sqrt(dt) * shocks
    prices = 100.0 * np.exp(np.cumsum(daily_returns, axis=0))
    dates = pd.bdate_range(end="2026-12-01", periods=days)
    frame = pd.DataFrame(np.round(prices, 2), columns=list(DEFAULT_TICKERS))
    frame.insert(0, "date", dates.strftime("%Y-%m-%d"))
    return frame.to_csv(index=False)


def _ensure_positive_definite(corr: np.ndarray, floor: float = 1e-6) -> np.ndarray:
    """Clamp eigenvalues if sample correlation is numerically near-singular."""
    sym = 0.5 * (corr + corr.T)
    eigenvalues, eigenvectors = np.linalg.eigh(sym)
    if np.all(eigenvalues > floor):
        return sym
    clipped = np.maximum(eigenvalues, floor)
    repaired = (eigenvectors * clipped) @ eigenvectors.T
    diag = np.sqrt(np.diag(repaired))
    normed = repaired / np.outer(diag, diag)
    np.fill_diagonal(normed, 1.0)
    return 0.5 * (normed + normed.T)


def parse_portfolio_csv(csv_text: str, total_value: float = 1_000_000.0) -> list[dict]:
    if not csv_text or not csv_text.strip():
        raise ValueError("Portfolio CSV is empty")
    frame = pd.read_csv(io.StringIO(csv_text.strip()))
    frame.columns = [str(col).strip().lower() for col in frame.columns]
    if "ticker" not in frame.columns:
        raise ValueError("Portfolio CSV must include a 'ticker' column")
    if "amount" in frame.columns:
        value_col = "amount"
        is_weight = False
    elif "weight" in frame.columns:
        value_col = "weight"
        is_weight = True
    else:
        raise ValueError("Portfolio CSV must include an 'amount' or 'weight' column")

    frame = frame.dropna(subset=["ticker", value_col])
    if frame.empty:
        raise ValueError("Portfolio CSV contains no valid rows")

    items: list[dict] = []
    for _, row in frame.iterrows():
        ticker = str(row["ticker"]).strip().upper()
        if not ticker:
            raise ValueError("Portfolio ticker cannot be blank")
        raw_val = float(row[value_col])
        if raw_val <= 0:
            raise ValueError(f"Portfolio value for {ticker} must be positive")
        items.append({"ticker": ticker, value_col: raw_val})

    if is_weight:
        weight_sum = sum(item["weight"] for item in items)
        if weight_sum <= 0:
            raise ValueError("Portfolio weights must sum to a positive number")
        return [
            {"ticker": item["ticker"], "amount": float(total_value) * (item["weight"] / weight_sum)}
            for item in items
        ]
    return items


def estimate_from_prices_csv(csv_text: str, tickers: list[str] | None = None) -> MarketSummary:
    if not csv_text or not csv_text.strip():
        raise ValueError("Historical prices CSV is empty")
    frame = pd.read_csv(io.StringIO(csv_text.strip()))
    frame.columns = [str(col).strip() for col in frame.columns]

    date_col = next((col for col in frame.columns if col.lower() == "date"), None)
    if date_col is not None:
        frame[date_col] = pd.to_datetime(frame[date_col], errors="coerce")
        frame = frame.sort_values(date_col).drop(columns=[date_col])

    frame.columns = [str(col).strip().upper() for col in frame.columns]
    if tickers:
        wanted = [t.strip().upper() for t in tickers]
        missing = [t for t in wanted if t not in frame.columns]
        if missing:
            raise ValueError(f"Historical prices CSV is missing ticker columns: {', '.join(missing)}")
        frame = frame[wanted]
    elif frame.empty or len(frame.columns) == 0:
        raise ValueError("Historical prices CSV must contain ticker price columns")

    numeric = frame.apply(pd.to_numeric, errors="coerce").dropna()
    if len(numeric) < 5:
        raise ValueError("Historical prices CSV needs at least 5 complete price rows")
    if (numeric <= 0).any().any():
        raise ValueError("Historical prices must all be strictly positive")

    log_returns = np.log(numeric / numeric.shift(1)).dropna()
    if len(log_returns) < 4:
        raise ValueError("Historical prices CSV needs at least 4 return observations")

    mean_log_annual = log_returns.mean(axis=0).to_numpy(dtype=float) * 252.0
    std_daily = log_returns.std(axis=0, ddof=1).to_numpy(dtype=float)
    vol_annual = np.maximum(std_daily * np.sqrt(252.0), 1e-4)
    # The simulator expects GBM arithmetic drift mu and applies the Ito
    # correction (-0.5 * sigma^2) when generating log returns. Convert the
    # observed annualized log-return mean back to mu to avoid subtracting the
    # half-variance term twice.
    mean_annual = mean_log_annual + 0.5 * vol_annual**2

    corr = log_returns.corr().fillna(0.0).to_numpy(dtype=float)
    np.fill_diagonal(corr, 1.0)
    corr = _ensure_positive_definite(corr)

    return MarketSummary(
        tickers=tuple(numeric.columns.tolist()),
        mean_returns=mean_annual,
        volatilities=vol_annual,
        correlation=corr,
        observations=int(len(log_returns)),
    )


def build_portfolio(
    portfolio_items: list[dict] | None = None,
    portfolio_csv: str | None = None,
    prices_csv: str | None = None,
    horizon_days: int = 10,
    total_value: float = 1_000_000.0,
) -> tuple[Portfolio, dict]:
    """Build a Portfolio from user inputs or defaults, returning `(portfolio, metadata)`."""
    if horizon_days < 1 or horizon_days > 1000:
        raise ValueError("horizon_days must be between 1 and 1000")

    if portfolio_csv and portfolio_csv.strip():
        items = parse_portfolio_csv(portfolio_csv, total_value=total_value)
    elif portfolio_items:
        items = []
        for entry in portfolio_items:
            ticker = str(entry["ticker"]).strip().upper()
            if not ticker:
                raise ValueError("Portfolio ticker cannot be blank")
            if "amount" in entry and entry["amount"] is not None:
                amount = float(entry["amount"])
            elif "weight" in entry and entry["weight"] is not None:
                amount = float(entry["weight"]) * float(total_value)
            else:
                raise ValueError(f"Portfolio entry for {ticker} requires 'amount' or 'weight'")
            if amount <= 0:
                raise ValueError(f"Amount for {ticker} must be positive")
            items.append({"ticker": ticker, "amount": amount})
    else:
        items = sample_portfolio_items()

    # Merge duplicate tickers cleanly
    merged: dict[str, float] = {}
    for item in items:
        merged[item["ticker"]] = merged.get(item["ticker"], 0.0) + float(item["amount"])

    tickers = list(merged.keys())
    values = np.array([merged[t] for t in tickers], dtype=float)
    weights = values / values.sum()

    if prices_csv and prices_csv.strip():
        summary = estimate_from_prices_csv(prices_csv, tickers=tickers)
        portfolio = Portfolio(
            tickers=summary.tickers,
            weights=weights,
            values=values,
            volatilities=summary.volatilities,
            correlation=summary.correlation,
            mean_returns=summary.mean_returns,
            horizon_days=horizon_days,
        )
        meta = {
            "market_source": "historical_csv",
            "observations": summary.observations,
            "tickers": list(summary.tickers),
        }
        return portfolio, meta

    # Fall back to calibrated defaults if tickers match DEFAULT_TICKERS, else deterministic synthetic stats
    default_idx = {ticker: idx for idx, ticker in enumerate(DEFAULT_TICKERS)}
    if all(t in default_idx for t in tickers):
        indices = [default_idx[t] for t in tickers]
        vols = DEFAULT_VOLS[indices]
        means = DEFAULT_MEANS[indices]
        corr = DEFAULT_CORR[np.ix_(indices, indices)]
        source = "default_calibrated"
    else:
        n = len(tickers)
        vols = np.array([0.20 + 0.03 * (idx % 4) for idx in range(n)], dtype=float)
        means = np.full(n, 0.08, dtype=float)
        corr = np.full((n, n), 0.30, dtype=float)
        np.fill_diagonal(corr, 1.0)
        corr = _ensure_positive_definite(corr)
        source = "synthetic_default"

    portfolio = Portfolio(
        tickers=tuple(tickers),
        weights=weights,
        values=values,
        volatilities=vols,
        correlation=corr,
        mean_returns=means,
        horizon_days=horizon_days,
    )
    return portfolio, {"market_source": source, "observations": 0, "tickers": tickers}
