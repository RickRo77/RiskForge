"""Matplotlib PNG plot generators for loss histogram and VaR convergence."""

from __future__ import annotations

import io

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def render_histogram_png(report: dict) -> bytes:
    edges = np.asarray(report["edges"], dtype=float)
    histogram = np.asarray(report["histogram"], dtype=float)
    midpoints = (edges[:-1] + edges[1:]) / 2.0
    widths = np.diff(edges)

    fig, ax = plt.subplots(figsize=(8.5, 4.4), dpi=140)
    tail_95 = float(report.get("var_95", 0.0))
    colors = ["#ef4444" if m >= tail_95 else "#3b82f6" for m in midpoints]
    ax.bar(midpoints, histogram, width=widths * 0.92, color=colors, alpha=0.85, edgecolor="none")

    ax.axvline(tail_95, color="#b91c1c", linestyle="--", linewidth=1.8, label=f"95% VaR: {tail_95:,.0f}")
    if "var_99" in report:
        v99 = float(report["var_99"])
        ax.axvline(v99, color="#7f1d1d", linestyle="-.", linewidth=1.8, label=f"99% VaR: {v99:,.0f}")
    if "es_95" in report:
        es95 = float(report["es_95"])
        ax.axvline(es95, color="#f59e0b", linestyle=":", linewidth=1.8, label=f"95% ES: {es95:,.0f}")

    ax.set_title(f"Portfolio Loss Distribution ({report.get('model', 'gbm').upper()}, {report.get('paths', 0):,} paths)")
    ax.set_xlabel("Loss (positive = loss, negative = gain)")
    ax.set_ylabel("Simulated Paths")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper right", fontsize=8.5)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def render_convergence_png(report: dict) -> bytes:
    convergence = report.get("convergence") or []
    fig, ax = plt.subplots(figsize=(8.5, 4.0), dpi=140)

    if convergence:
        paths = [point["paths"] for point in convergence]
        var95 = [point.get("var_95", report.get("var_95", 0.0)) for point in convergence]
        ax.plot(paths, var95, marker="o", color="#2563eb", linewidth=2, label="95% VaR")

        if all("ci_low" in point and "ci_high" in point for point in convergence):
            lows = [point["ci_low"] for point in convergence]
            highs = [point["ci_high"] for point in convergence]
            ax.fill_between(paths, lows, highs, color="#93c5fd", alpha=0.35, label="95% Bootstrap CI")
    else:
        ax.plot([report.get("paths", 0)], [report.get("var_95", 0.0)], marker="o")

    ax.set_title("Monte Carlo VaR Convergence vs. Simulated Paths")
    ax.set_xlabel("Cumulative Simulated Paths")
    ax.set_ylabel("95% VaR")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8.5)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
