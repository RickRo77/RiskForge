from fastapi.testclient import TestClient

from riskforge.coordinator.api import app


def test_health_and_job_api():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    response = client.post("/jobs", json={"paths": 1000, "seed": 42})
    assert response.status_code == 200
    job = client.get(response.json()["report_url"])
    assert job.json()["status"] == "completed"

