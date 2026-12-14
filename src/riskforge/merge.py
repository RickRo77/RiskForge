"""Merge integer histogram summaries and exact bin/tail loss accumulators."""

from __future__ import annotations

import numpy as np


def merge_chunks(chunks: list[dict]) -> dict:
    if not chunks:
        raise ValueError("at least one chunk is required")

    bins = len(chunks[0]["histogram"])
    histogram = np.sum([np.asarray(chunk["histogram"], dtype=np.int64) for chunk in chunks], axis=0)

    has_bin_sums = all("bin_loss_sums" in chunk for chunk in chunks)
    if has_bin_sums:
        bin_loss_sums = np.sum([np.asarray(chunk["bin_loss_sums"], dtype=np.float64) for chunk in chunks], axis=0)
    else:
        bin_loss_sums = np.zeros(bins, dtype=np.float64)

    merged = {
        "histogram": histogram.astype(int).tolist(),
        "count": int(sum(c["count"] for c in chunks)),
        "sum": float(sum(c["sum"] for c in chunks)),
        "sum_sq": float(sum(c["sum_sq"] for c in chunks)),
        "underflow_count": int(sum(c.get("underflow_count", 0) for c in chunks)),
        "underflow_sum": float(sum(c.get("underflow_sum", 0.0) for c in chunks)),
        "overflow_count": int(sum(c.get("overflow_count", 0) for c in chunks)),
        "overflow_sum": float(sum(c.get("overflow_sum", 0.0) for c in chunks)),
    }
    if has_bin_sums:
        merged["bin_loss_sums"] = bin_loss_sums.astype(float).tolist()

    if all("asset_loss_sums" in chunk for chunk in chunks):
        asset_loss_sums = np.sum([np.asarray(chunk["asset_loss_sums"], dtype=np.float64) for chunk in chunks], axis=0)
        merged["asset_loss_sums"] = asset_loss_sums.astype(float).tolist()

    return merged
