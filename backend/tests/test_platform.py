from fastapi.testclient import TestClient

from app.main import app
from app.services.memory_layer import cosine, embed


def client():
    with TestClient(app) as test_client:
        yield test_client


def test_embed_ranks_related_text_higher():
    related = cosine(embed("Priya prefers short emails not decks"), embed("short emails instead of decks for Priya"))
    unrelated = cosine(embed("Priya prefers short emails not decks"), embed("the stadium lights were orange at dawn"))
    assert related > unrelated


def test_workspace_and_risk_order(client):
    assert client.get("/api/health").json()["ok"] is True
    customers = client.get("/api/customers").json()
    by_id = {row["id"]: row for row in customers}
    assert "cust_vela" in by_id and "cust_lumen" in by_id
    vela = by_id["cust_vela"]["deal"]
    lumen = by_id["cust_lumen"]["deal"]
    orbit = by_id["cust_orbit"]["deal"]
    assert lumen["health_score"] < vela["health_score"]
    assert lumen["risk_level"] == "critical"
    assert vela["risk_level"] in {"watch", "at_risk"}
    assert orbit["health_score"] >= 90
    assert by_id["cust_vela"]["memory_count"] > 3


def test_followup_is_grounded(client):
    deal_id = client.get("/api/customers/cust_vela").json()["deal"]["id"]
    draft = client.post(f"/api/deals/{deal_id}/followup", json={"channel": "email"}).json()
    assert draft["grounded_in"]
    assert draft["grounded_in"][0][:48] in draft["body"]
    assert "Priya" in draft["body"]


def test_memory_lab_learns(client):
    assert client.post("/api/lab/reset").status_code == 200
    last = None
    for _ in range(4):
        response = client.post("/api/lab/step")
        assert response.status_code == 200
        last = response.json()["latest"]
    assert last["coverage_with"] >= 0.99
    assert last["coverage_without"] <= 0.01
    assert last["forgotten"]
    assert last["health_with"] < last["health_without"]
    assert last["advantage"] > 0.9


def test_coach_battlecard_and_new_memory(client):
    review = client.get("/api/coach").json()
    assert review["win_reasons"] and review["loss_reasons"]
    assert any("economic buyer" in item.lower() for item in review["win_reasons"])
    card = client.post("/api/competitors/comp_nimbus/battlecard").json()
    assert card["say_this"]
    assert card["record"]["losses"] >= 1
    created = client.post(
        "/api/customers",
        json={"name": "Paper Mill Co", "industry": "Manufacturing", "amount": 125000, "summary": "New logo, no history yet."},
    ).json()
    before = created["customer"]["memory_count"]
    updated = client.post(
        f"/api/customers/{created['customer']['id']}/interactions",
        json={
            "title": "First call",
            "body": "The buyer is worried about price and will not review a 40-page deck. They already have Salesforce.",
            "outcome": "held",
        },
    ).json()
    assert updated["customer"]["memory_count"] > before
    themes = client.get("/api/objections").json()["themes"]
    assert any(item["worked"] >= 1 and item["failed"] >= 1 for item in themes)
    analytics = client.get("/api/analytics").json()
    assert analytics["kpis"]["memories"] > 10
    assert analytics["trend"]
