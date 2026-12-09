"""CPU-heavy local jobs used to demonstrate coordinator HPA scaling."""

from locust import HttpUser, between, task


class RiskForgeUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task
    def submit_local_job(self) -> None:
        with self.client.post("/jobs", json={"paths": 50_000, "seed": 42}, name="submit local job", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}")
