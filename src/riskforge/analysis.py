"""VaR, Expected Shortfall, and histogram bootstrap confidence interval analysis."""

from __future__ import annotations

import numpy as np


def quantile_from_histogram(
    histogram: list[int] | np.ndarray,
    edges: np.ndarray,
    quantile: float,
    underflow_count: int = 0,
    overflow_count: int = 0,
) -> float:
    hist = np.asarray(histogram, dtype=np.int64)
    total = int(hist.sum()) + int(underflow_count) + int(overflow_count)
    if total < 1:
        return 0.0
    target = max(1, int(np.ceil(total * quantile)))
    if target <= underflow_count:
        return float(edges[0])
    adjusted_target = target - int(underflow_count)
    cumulative = np.cumsum(hist)
    if adjusted_target > int(cumulative[-1]):
        return float(edges[-1])
    index = int(np.searchsorted(cumulative, adjusted_target, side="left"))
    index = min(index, len(hist) - 1)
    prev_cum = int(cumulative[index - 1]) if index > 0 else 0
    bin_count = int(hist[index])
    if bin_count <= 0:
        return float(edges[index + 1])
    fraction = (adjusted_target - prev_cum) / bin_count
    return float(edges[index] + fraction * (edges[index + 1] - edges[index]))


def _expected_shortfall(summary: dict, edges: np.ndarray, var_value: float) -> float:
    histogram = np.asarray(summary["histogram"], dtype=np.int64)
    midpoints = (edges[:-1] + edges[1:]) / 2.0
    bin_loss_sums = summary.get("bin_loss_sums")
    overflow_count = int(summary.get("overflow_count", 0))
    overflow_sum = float(summary.get("overflow_sum", 0.0))

    tail_mask = midpoints >= var_value
    tail_count = int(histogram[tail_mask].sum()) + overflow_count
    if tail_count <= 0:
        return float(var_value)

    if bin_loss_sums is not None:
        sums = np.asarray(bin_loss_sums, dtype=np.float64)
        tail_sum = float(sums[tail_mask].sum()) + overflow_sum
    else:
        tail_sum = float((midpoints[tail_mask] * histogram[tail_mask]).sum()) + overflow_count * float(edges[-1])
    return float(tail_sum / tail_count)


def bootstrap_var_ci(
    summary: dict,
    edges: np.ndarray,
    quantile: float = 0.95,
    confidence: float = 0.95,
    samples: int = 300,
    seed: int = 42,
) -> tuple[float, float]:
    """Bootstrap confidence interval of a VaR quantile via multinomial resampling of merged counts."""
    histogram = np.asarray(summary["histogram"], dtype=np.int64)
    underflow = int(summary.get("underflow_count", 0))
    overflow = int(summary.get("overflow_count", 0))
    counts = np.concatenate(([underflow], histogram, [overflow])).astype(np.float64)
    total = int(counts.sum())
    if total < 2:
        val = quantile_from_histogram(histogram, edges, quantile, underflow, overflow)
        return val, val

    probs = counts / total
    rng = np.random.default_rng(seed)
    resamples = rng.multinomial(total, probs, size=samples)
    vars_boot = np.empty(samples, dtype=float)
    for idx in range(samples):
        row = resamples[idx]
        vars_boot[idx] = quantile_from_histogram(
            row[1:-1],
            edges,
            quantile,
            underflow_count=int(row[0]),
            overflow_count=int(row[-1]),
        )
    alpha = (1.0 - confidence) / 2.0
    return float(np.quantile(vars_boot, alpha)), float(np.quantile(vars_boot, 1.0 - alpha))


def analyze(
    summary: dict,
    edges: np.ndarray,
    confidence_levels: tuple[float, ...] | list[float] = (0.95, 0.99),
    seed: int = 42,
    tickers: tuple[str, ...] | list[str] | None = None,
    portfolio_values: list[float] | None = None,
    model: str = "gbm",
    student_df: int = 5,
    portfolio_value: float | None = None,
) -> dict:
    histogram = np.asarray(summary["histogram"], dtype=np.int64)
    underflow = int(summary.get("underflow_count", 0))
    overflow = int(summary.get("overflow_count", 0))
    count = max(int(summary["count"]), 1)

    levels = sorted({round(float(lvl), 4) for lvl in confidence_levels})
    result: dict = {}
    ci_by_level: dict[str, list[float]] = {}
    metrics_by_level: dict[str, dict] = {}

    for pct in levels:
        label = str(int(round(pct * 100))) if abs(pct * 100 - round(pct * 100)) < 1e-6 else f"{pct * 100:.1f}"
        var = quantile_from_histogram(histogram, edges, pct, underflow_count=underflow, overflow_count=overflow)
        es = _expected_shortfall(summary, edges, var)
        ci_low, ci_high = bootstrap_var_ci(summary, edges, quantile=pct, seed=seed + int(round(pct * 100)))
        result[f"var_{label}"] = var
        result[f"es_{label}"] = es
        ci_by_level[label] = [ci_low, ci_high]
        metrics_by_level[label] = {"confidence": pct, "var": var, "es": es, "ci_low": ci_low, "ci_high": ci_high}

    # Ensure standard 95/99 keys exist for downstream checks/dashboard compatibility
    for std_pct in (0.95, 0.99):
        std_key = str(int(std_pct * 100))
        if f"var_{std_key}" not in result:
            var = quantile_from_histogram(histogram, edges, std_pct, underflow_count=underflow, overflow_count=overflow)
            result[f"var_{std_key}"] = var
            result[f"es_{std_key}"] = _expected_shortfall(summary, edges, var)
            ci_low, ci_high = bootstrap_var_ci(summary, edges, quantile=std_pct, seed=seed + int(std_pct * 100))
            ci_by_level[std_key] = [ci_low, ci_high]

    mean_loss = float(summary["sum"] / count)
    variance = max(float(summary["sum_sq"] / count) - mean_loss**2, 0.0)
    std_loss = float(np.sqrt(variance))
    ref_value = float(portfolio_value) if portfolio_value else max(abs(float(edges[-1])), 1.0)
    ci_95 = ci_by_level["95"]
    ci_width_pct = 100.0 * (ci_95[1] - ci_95[0]) / max(ref_value, 1.0)

    result.update(
        {
            "mean_loss": mean_loss,
            "std_loss": std_loss,
            "confidence_intervals": ci_by_level,
            "metrics": metrics_by_level,
            "var_95_ci_width_pct": round(ci_width_pct, 6),
            "histogram": histogram.tolist(),
            "edges": edges.tolist(),
            "underflow_count": underflow,
            "overflow_count": overflow,
            "model": model,
            "model_note": (
                "GBM assumes normally distributed log-returns and underestimates extreme crash (tail) risk."
                if model == "gbm"
                else f"Multivariate Student-t (df={student_df}) captures heavier joint tail losses than GBM."
            ),
        }
    )

    if tickers and "asset_loss_sums" in summary:
        asset_sums = summary["asset_loss_sums"]
        contributions = []
        for idx, ticker in enumerate(tickers):
            entry = {
                "ticker": ticker,
                "mean_loss": float(asset_sums[idx] / count),
            }
            if portfolio_values and idx < len(portfolio_values):
                entry["allocation"] = float(portfolio_values[idx])
            contributions.append(entry)
        result["asset_contributions"] = contributions

    return result
