import asyncio

import httpx

from riskforge.coordinator.api import app
from riskforge.market_data import sample_prices_csv


def test_health_ready_version_and_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKFORGE_DATA_DIR", str(tmp_path))

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/health")).json() == {"status": "ok"}
            assert (await client.get("/ready")).json() == {"status": "ready"}
            assert "git_sha" in (await client.get("/version")).json()
            ui = await client.get("/")
            assert ui.status_code == 200
            assert "RiskForge" in ui.text
            sample = await client.get("/sample-data")
            assert sample.status_code == 200
            assert len(sample.json()["portfolio"]) == 5

    asyncio.run(run())


def test_custom_portfolio_csv_student_t_and_exports(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKFORGE_DATA_DIR", str(tmp_path))

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            payload = {
                "paths": 10_000,
                "horizon_days": 15,
                "confidence_levels": [0.95, 0.99],
                "model": "student_t",
                "student_df": 5,
                "seed": 42,
                "portfolio_csv": "ticker,weight\nAAPL,0.5\nMSFT,0.5\n",
                "prices_csv": sample_prices_csv(days=60),
                "total_value": 2_000_000,
            }
            response = await client.post("/jobs", json=payload)
            assert response.status_code == 200
            report_url = response.json()["report_url"]

            report = (await client.get(report_url)).json()
            assert report["status"] == "completed"
            assert report["model"] == "student_t"
            assert report["horizon_days"] == 15
            assert report["portfolio_value"] == 2_000_000.0
            assert report["market_source"] == "historical_csv"
            assert report["var_99"] >= report["var_95"] > 0
            assert report["es_99"] >= report["var_99"]
            assert len(report["asset_contributions"]) == 2

            csv_resp = await client.get(f"{report_url}/export.csv")
            assert csv_resp.status_code == 200
            assert "var_95" in csv_resp.text

            hist_png = await client.get(f"{report_url}/plots/histogram.png")
            assert hist_png.status_code == 200
            assert hist_png.content[:8] == b"\x89PNG\r\n\x1a\n"

            conv_png = await client.get(f"{report_url}/plots/convergence.png")
            assert conv_png.status_code == 200
            assert conv_png.content[:8] == b"\x89PNG\r\n\x1a\n"

    asyncio.run(run())


def test_full_paths_run_when_adaptive_stopping_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKFORGE_DATA_DIR", str(tmp_path))

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/jobs", json={"paths": 250_000, "seed": 42, "adaptive_stopping": False})
            assert resp.status_code == 200
            report = (await client.get(resp.json()["report_url"])).json()
            assert report["mode"] == "distributed"
            assert report["paths"] == 250_000
            assert report["chunks"] == 3
            assert report["stopped_early"] is False

    asyncio.run(run())


def test_validation_rejects_bad_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKFORGE_DATA_DIR", str(tmp_path))

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            bad_conf = await client.post("/jobs", json={"paths": 1000, "confidence_levels": [0.2]})
            assert bad_conf.status_code == 422

            bad_prices = await client.post(
                "/jobs",
                json={"paths": 1000, "portfolio": [{"ticker": "UNKNOWN_TICKER", "amount": 1000}], "prices_csv": sample_prices_csv()},
            )
            assert bad_prices.status_code == 422

    asyncio.run(run())
