import time

import pytest
from fastapi.testclient import TestClient

from polybot import api as api_mod


@pytest.fixture
def client(settings, monkeypatch):
    for fn in (api_mod.settings, api_mod.store, api_mod.pipeline, api_mod.bot):
        fn.cache_clear()
    monkeypatch.setattr(api_mod, "settings", lambda: settings)
    yield TestClient(api_mod.app)
    for fn in (api_mod.store, api_mod.pipeline, api_mod.bot):
        fn.cache_clear()


def test_meta_marks_demo_data(client):
    m = client.get("/api/meta").json()
    assert m["mode"] == "mock" and m["demo_data"] is True


def test_run_review_and_decide(client):
    run_id = client.post("/api/runs", json={"languages": ["fr"], "suite": "smoke"}).json()["id"]
    for _ in range(100):
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] != "running":
            break
        time.sleep(0.05)
    assert run["status"] == "finished" and run["done"] == run["total"] > 0
    items = client.get("/api/reviews", params={"run_id": run_id}).json()["items"]
    assert len(items) == run["total"]
    rid = items[0]["id"]
    r = client.post(f"/api/reviews/{rid}/decision", json={"decision": "reject", "reason": " "})
    assert r.status_code == 422
    r = client.post(
        f"/api/reviews/{rid}/decision", json={"decision": "reject", "reason": "wrong amount"}
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_benchmark_empty_state_ignores_mock(client):
    b = client.get("/api/benchmark/latest").json()
    assert b["available"] is False and b["message"]
