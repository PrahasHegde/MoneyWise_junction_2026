import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


def test_health_and_status():
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/status").json()
    assert s["provider"] == "offline" and s["ai"] is False


@pytest.mark.parametrize("path", [
    "/api/customers", "/api/aino/overview", "/api/aino/baskets", "/api/aino/trend",
    "/api/aino/explore?group_by=weekday", "/api/mikko/explore?group_by=source_bank&other_banks=false",
    "/api/aino/transactions?limit=5", "/api/aino/whatif?category=Restaurants&reduce_pct=30",
    "/api/aino/categories", "/", "/app.js", "/style.css", "/charts.js",
])
def test_endpoints_ok(path):
    assert client.get(path).status_code == 200


def test_unknown_customer_is_404():
    assert client.get("/api/nobody/overview").status_code == 404


def test_bad_period_is_400_not_500():
    r = client.get("/api/aino/baskets?period=next_century")
    assert r.status_code == 400 and "period" in r.json()["detail"]


@pytest.mark.parametrize("body", [
    {"customer_id": "aino", "message": ""},
    {"customer_id": "aino", "message": "x" * 1001},
    {"customer_id": "aino"},
])
def test_chat_validates_input(body):
    assert client.post("/api/chat", json=body).status_code == 422


def test_reclassify_rejects_unknown_basket():
    r = client.post("/api/aino/reclassify", json={"basket": "luxury", "category": "Taxi"})
    assert r.status_code == 422


@pytest.mark.parametrize("q,expect", [
    ("How much did I spend on taxis last month?", "41.31"),
    ("What kind of spender am I?", "Small-Ticket"),
    ("What is safe for me to spend this week?", "this week"),
    ("How much could I save if I reduced dining out by 20%?", "/month"),
])
def test_offline_coach_answers_challenge_questions(q, expect):
    r = client.post("/api/chat", json={"customer_id": "aino", "message": q}).json()
    assert r["engine"] == "offline"
    assert expect in r["text"]
    assert r["session_id"]


def test_chat_response_escapes_nothing_dangerous_from_merchants():
    # merchant text is data; the API returns plain strings and the UI escapes them
    r = client.get("/api/aino/transactions?limit=3").json()
    assert all(isinstance(t["merchant"], str) for t in r)


@pytest.mark.parametrize("path", [
    "/api/aino/transactions?limit=-5", "/api/aino/transactions?limit=100000",
    "/api/aino/whatif?reduce_pct=1000", "/api/aino/whatif?annual_return=5",
])
def test_out_of_range_params_are_422(path):
    assert client.get(path).status_code == 422


@pytest.mark.parametrize("path", ["/api/aino/whatif?basket=bogus", "/api/aino/explore?basket=bogus",
                                  "/api/aino/explore?group_by=planet", "/api/aino/explore?period=2026-13"])
def test_bad_filters_are_400(path):
    assert client.get(path).status_code == 400


def test_unknown_api_path_is_json_404():
    r = client.get("/api/does/not/exist")
    assert r.status_code == 404 and r.json()["detail"]


def test_static_types_and_manifest():
    assert "javascript" in client.get("/app.js").headers["content-type"]
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/").headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("q,expect", [
    ("Paljonko käytin Woltiin tänä vuonna?", "Wolt"),
    ("How much did I spend on bananas?", "couldn't find"),
    ("What if I cut coffee by 0%?", "/month"),
])
def test_offline_coach_edge_questions(q, expect):
    r = client.post("/api/chat", json={"customer_id": "aino", "message": q}).json()
    assert expect in r["text"]


def test_chat_rate_limit(monkeypatch):
    monkeypatch.setattr(main, "CHAT_LIMIT", 2)
    monkeypatch.setattr(main, "_chat_hits", {})
    codes = [client.post("/api/chat", json={"customer_id": "aino", "message": "hi"},
                         headers={"x-forwarded-for": "203.0.113.9"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
