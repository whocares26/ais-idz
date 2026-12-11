"""Run an end-to-end HTTP smoke check on a running demo or restored test copy."""
import os

import httpx

from simulator.main import demo


def verify(response):
    response.raise_for_status()
    return response.json()


def main():
    with httpx.Client(base_url=os.environ["API_URL"], timeout=45,
                      headers={"X-Activation-Request": "1"}) as client:
        try:
            account = verify(client.post("/auth/login", json=dict(
                login="analyst", password=os.environ["ANALYST_PASSWORD"],
            )))
            assert account["role"] == "ANALYST"
            external_id, counts = demo()
            assert dict(counts) == {"accepted": 1, "duplicate": 1, "rejected": 1}
            log = verify(client.get("/events", params={"q": external_id}))
            assert log["total"] == 1 and log["items"][0]["external_id"] == external_id
            overview = verify(client.get("/analytics/overview"))
            assert overview["registered"] > 0 and overview["funnel"][0]["count"] == overview["registered"]
            users = verify(client.get("/service-users", params={"state": "eligible"}))
            candidate = users["items"][0]
            request = dict(ids=[candidate["id"]], mode="demo")
            first = verify(client.post("/predictions", json=request))["items"][0]
            second = verify(client.post("/predictions", json=request))
            assert 0 <= first["activation_score"] <= 1
            assert second["reused"] == 1 and second["items"][0]["id"] == first["id"]
            print(f"Прогноз проверен: {candidate['external_id']}, ID {candidate['id']}, "
                  f"оценка {first['activation_score']:.6f}, версия {first['model_run_id']}.")
        finally:
            client.post("/auth/logout", json={})


if __name__ == "__main__":
    main()
