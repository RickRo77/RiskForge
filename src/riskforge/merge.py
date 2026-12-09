"""Merge integer histogram summaries."""

import numpy as np


def merge_chunks(chunks: list[dict]) -> dict:
    if not chunks:
        raise ValueError("at least one chunk is required")
    histogram = np.sum([np.asarray(chunk["histogram"], dtype=np.int64) for chunk in chunks], axis=0)
    return {"histogram": histogram.astype(int).tolist(), "count": sum(c["count"] for c in chunks), "sum": sum(c["sum"] for c in chunks), "sum_sq": sum(c["sum_sq"] for c in chunks)}

