import numpy as np
import pytest

from riskforge.adaptive import should_stop
from riskforge.analysis import analyze
from riskforge.market_data import build_portfolio, parse_portfolio_csv, sample_portfolio_csv, sample_prices_csv
from riskforge.merge import merge_chunks
from riskforge.simulation import default_portfolio, edges_for, simulate_chunk
from riskforge.sizing import choose_mode


def test_simulation_is_reproducible():
    p = default_portfolio()
    edges = edges_for(p.value)
    assert simulate_chunk(p, 0, 1000, 42, edges) == simulate_chunk(p, 0, 1000, 42, edges)


@pytest.mark.parametrize("model", ["gbm", "student_t"])
def test_merge_and_split_equivalence(model):
    p = default_portfolio()
    edges = edges_for(p.value, volatility=p.approximate_annual_volatility, horizon_days=p.horizon_days)
    chunks = [
        simulate_chunk(p, index * 1000, 1000, 42, edges, chunk_index=index, model=model, student_df=5)
        for index in range(4)
    ]
    single_worker = merge_chunks(chunks)
    two_workers = merge_chunks([merge_chunks([chunks[0], chunks[2]]), merge_chunks([chunks[1], chunks[3]])])
    assert single_worker["histogram"] == two_workers["histogram"]
    assert single_worker["count"] == two_workers["count"]
    assert np.allclose(single_worker["bin_loss_sums"], two_workers["bin_loss_sums"], rtol=1e-12, atol=1e-9)
    assert np.isclose(single_worker["sum"], two_workers["sum"], rtol=1e-12)
    r1 = analyze(single_worker, edges, model=model)
    r2 = analyze(two_workers, edges, model=model)
    assert r1["var_95"] == r2["var_95"]
    assert r1["var_99"] == r2["var_99"]
    assert np.isclose(r1["es_95"], r2["es_95"], rtol=1e-12)
    assert np.isclose(r1["es_99"], r2["es_99"], rtol=1e-12)


def test_student_t_has_heavier_tail_than_gbm():
    p = default_portfolio()
    edges = edges_for(p.value, volatility=p.approximate_annual_volatility, horizon_days=p.horizon_days)
    gbm = analyze(simulate_chunk(p, 0, 20_000, 42, edges, model="gbm"), edges, model="gbm")
    t_dist = analyze(
        simulate_chunk(p, 0, 20_000, 42, edges, model="student_t", student_df=4),
        edges,
        model="student_t",
        student_df=4,
    )
    assert t_dist["es_99"] > gbm["es_99"]


def test_csv_portfolio_and_historical_prices_calibration():
    portfolio, meta = build_portfolio(
        portfolio_csv=sample_portfolio_csv(),
        prices_csv=sample_prices_csv(days=120),
        horizon_days=20,
    )
    assert meta["market_source"] == "historical_csv"
    assert meta["observations"] == 119
    assert portfolio.horizon_days == 20
    assert np.isclose(portfolio.value, 1_000_000.0)
    chol = np.linalg.cholesky(portfolio.correlation)
    assert chol.shape == (5, 5)


def test_weighted_portfolio_csv():
    items = parse_portfolio_csv("ticker,weight\nAAPL,0.6\nMSFT,0.4\n", total_value=500_000.0)
    assert items == [{"ticker": "AAPL", "amount": 300_000.0}, {"ticker": "MSFT", "amount": 200_000.0}]


def test_sizing_boundaries():
    assert choose_mode(199_999, 200_000, 100_000, 5, 6)["mode"] == "local"
    assert choose_mode(200_000, 200_000, 100_000, 5, 6)["mode"] == "distributed"
    assert choose_mode(1_000_000, 200_000, 100_000, 5, 6)["workers"] == 2


def test_adaptive_stopping_requires_multiple_observations_or_narrow_ci():
    stop_one, _ = should_stop([50_000.0], 1.0, 1_000_000.0)
    assert stop_one is False
    stop_narrow, width = should_stop([50_000.0, 50_100.0, 50_050.0], 1.0, 1_000_000.0)
    assert stop_narrow is True
    assert width < 1.0
