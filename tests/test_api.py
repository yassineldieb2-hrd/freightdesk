"""HTTP contract: auth, envelope, validation, every required endpoint, end-to-end through the API."""
from fastapi.testclient import TestClient


def test_health_is_public(client):
    r = TestClient(client.app).get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert r.json()["data"]["database"] == "ok"


def test_auth_required(client):
    anon = TestClient(client.app)
    for path in ("/dashboard", "/vehicles", "/incidents"):
        r = anon.get(path)
        assert r.status_code == 401
        assert r.json() == {"ok": False, "error": {"code": "unauthorized", "message": r.json()["error"]["message"],
                                                    "details": None}}
    assert anon.get("/vehicles", headers={"X-API-Key": "wrong"}).status_code == 401


def test_list_endpoints(client):
    for path, n in (("/vehicles", 15), ("/drivers", 15), ("/shipments", 30)):
        r = client.get(path)
        assert r.status_code == 200 and r.json()["ok"] and len(r.json()["data"]) == n, path
    assert len(client.get("/customers").json()["data"]) >= 3
    d = client.get("/dashboard").json()["data"]
    assert d and isinstance(d, dict)
    assert client.get("/activity").status_code == 200
    assert client.get("/incidents").json()["data"] == []


def test_filters(client):
    rows = client.get("/vehicles", params={"status": "available"}).json()["data"]
    assert rows and all(v["status"] == "available" for v in rows)


def test_not_found_and_validation_envelopes(client):
    r = client.get("/incidents/99999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.post("/incidents", json={"text": ""})
    assert r.status_code == 422 and r.json()["ok"] is False and r.json()["error"]["code"] == "validation_error"
    r = client.post("/simulate", json={"scenario": "meteor_strike"})
    assert r.status_code == 422


def test_post_incident_and_analyse(client, scenario):
    s = scenario["warehouse_delay"]
    r = client.post("/incidents", json={"text": s["message"], "sender_phone": s["phone"], "external_id": "api-1"})
    assert r.status_code == 201
    body = r.json()["data"]
    assert body["duplicate"] is False
    inc = body["incident"]
    assert inc["delay_minutes"] == 120
    again = client.post("/incidents", json={"text": s["message"], "sender_phone": s["phone"], "external_id": "api-1"})
    assert again.status_code == 200 and again.json()["data"]["duplicate"] is True
    assert again.json()["data"]["incident"]["id"] == inc["id"]
    a = client.post(f"/incidents/{inc['id']}/analyse")
    assert a.status_code == 200 and a.json()["ok"]
    full = client.get(f"/incidents/{inc['id']}").json()["data"]
    assert full["status"] == "awaiting_approval" and full["recommendations"]


def test_simulate_all_three_scenarios(client):
    r1 = client.post("/simulate", json={"scenario": "warehouse_delay"}).json()["data"]["incident"]
    r2 = client.post("/simulate", json={"scenario": "breakdown"}).json()["data"]["incident"]
    r3 = client.post("/simulate", json={"scenario": "uncertain_delay"}).json()["data"]["incident"]
    assert r1["status"] == "awaiting_approval" and r1["delay_minutes"] == 120
    assert r2["status"] == "awaiting_approval" and r2["recommendations"][0]["action_type"] == "reassign_shipment"
    assert r3["status"] == "needs_clarification" and r3["delay_minutes"] is None


def test_analyse_unknown_delay_is_409(client):
    inc = client.post("/simulate", json={"scenario": "uncertain_delay"}).json()["data"]["incident"]
    r = client.post(f"/incidents/{inc['id']}/analyse")
    assert r.status_code == 409 and r.json()["error"]["code"] in ("needs_clarification", "delay_unknown")


def test_approve_and_reject_endpoints(client):
    a = client.post("/simulate", json={"scenario": "breakdown"}).json()["data"]["incident"]
    r = client.post(f"/incidents/{a['id']}/approve", json={"decided_by": "dispatcher.api"})
    assert r.status_code == 200 and r.json()["data"]["decision"] == "approved"
    assert client.post(f"/incidents/{a['id']}/approve", json={"decided_by": "x"}).status_code == 409
    assert client.post(f"/incidents/{a['id']}/approve", json={}).status_code == 422   # decided_by required

    b = client.post("/simulate", json={"scenario": "warehouse_delay"}).json()["data"]["incident"]
    r = client.post(f"/incidents/{b['id']}/reject", json={"decided_by": "dispatcher.api", "reason": "wait"})
    assert r.status_code == 200
    assert client.get(f"/incidents/{b['id']}").json()["data"]["status"] == "rejected"


def test_notifications_and_dispatch(client):
    a = client.post("/simulate", json={"scenario": "breakdown"}).json()["data"]["incident"]
    client.post(f"/incidents/{a['id']}/approve", json={"decided_by": "d"})
    r = client.post("/notifications/dispatch", params={"incident_id": a["id"]})
    assert r.status_code == 200
    rows = client.get("/notifications", params={"incident_id": a["id"]}).json()["data"]
    assert rows and all(n["status"] == "sent_simulated" and n["delivery_mode"] == "simulated" for n in rows)


def test_demo_reset(client):
    client.post("/simulate", json={"scenario": "breakdown"})
    r = client.post("/demo/reset")
    assert r.status_code == 200 and r.json()["data"]["shipments"] == 30
    assert client.get("/incidents").json()["data"] == []


def test_simulate_via_n8n_without_config_is_clear_error(client):
    r = client.post("/simulate", json={"scenario": "breakdown", "via": "n8n"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "n8n_not_configured"
