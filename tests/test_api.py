import asyncio

import httpx

from riskforge.coordinator.api import app


def test_health_and_job_api():
    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/health")).json() == {"status": "ok"}
            response = await client.post("/jobs", json={"paths": 1000, "seed": 42})
            assert response.status_code == 200
            job = await client.get(response.json()["report_url"])
            assert job.json()["status"] == "completed"

    asyncio.run(run())

