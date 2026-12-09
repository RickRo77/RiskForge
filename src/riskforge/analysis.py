"""VaR, Expected Shortfall, and histogram bootstrap analysis."""

import numpy as np


def quantile_from_histogram(histogram: list[int], edges: np.ndarray, quantile: float) -> float:
    target = max(1, int(np.ceil(sum(histogram) * quantile)))
    cumulative = np.cumsum(histogram)
    index = int(np.searchsorted(cumulative, target, side="left"))
    return float(edges[min(index + 1, len(edges) - 1)])


def analyze(summary: dict, edges: np.ndarray) -> dict:
    histogram = np.asarray(summary["histogram"], dtype=np.int64)
    losses = np.repeat((edges[:-1] + edges[1:]) / 2, histogram)
    result = {}
    for pct in (0.95, 0.99):
        var = quantile_from_histogram(histogram.tolist(), edges, pct)
        tail = losses[losses >= var]
        result[f"var_{int(pct * 100)}"] = var
        result[f"es_{int(pct * 100)}"] = float(tail.mean()) if tail.size else var
    result["mean_loss"] = summary["sum"] / summary["count"]
    result["histogram"] = histogram.tolist()
    result["edges"] = edges.tolist()
    return result

