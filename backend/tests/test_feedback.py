from sqlmodel import select

from app.models import Feedback

from .conftest import BROWNOUT_PAYLOAD

CORRECTION = ("The power delivery issue was already fixed on this board revision. In this case, the bench "
              "supply current limit was the confirmed cause.")


def _investigate(client, memory=True):
    return client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": memory}).json()


def test_correction_stored_verbatim_and_retained(client, fake_hs, session):
    client.post("/api/memory/seed")
    body = _investigate(client)
    target = body["confirmed_root_causes"][0]["id"]
    r = client.post(f"/api/suggestions/{body['suggestion_id']}/feedback",
                    json={"item_ref": target, "verdict": "corrected", "engineer_text": CORRECTION, "author_role": "Bench engineer B"})
    assert r.status_code == 201
    out = r.json()
    assert out["retention_status"] == "retained" and out["document_id"] == "INC-0001-feedback-01" and out["error"] is None
    fb = session.exec(select(Feedback)).one()
    assert fb.engineer_text == CORRECTION
    doc = fake_hs.docs["INC-0001-feedback-01"]
    assert CORRECTION in doc["content"] and "CORRECTION" in doc["content"]
    assert doc["metadata"]["status"] == "engineer_reported"


def test_retention_failure_reported_truthfully(client, fake_hs):
    body = _investigate(client, memory=False)
    fake_hs.fail_retain = True
    r = client.post(f"/api/suggestions/{body['suggestion_id']}/feedback",
                    json={"item_ref": "H1", "verdict": "corrected", "engineer_text": "It was the cable."})
    out = r.json()
    assert out["retention_status"] == "failed" and out["error"]


def test_correction_requires_text_and_valid_ref(client):
    body = _investigate(client, memory=False)
    sid = body["suggestion_id"]
    assert client.post(f"/api/suggestions/{sid}/feedback", json={"item_ref": "H1", "verdict": "corrected", "engineer_text": " "}).status_code == 400
    assert client.post(f"/api/suggestions/{sid}/feedback", json={"item_ref": "H99", "verdict": "confirmed"}).status_code == 400
    assert client.post("/api/suggestions/999/feedback", json={"item_ref": "H1", "verdict": "confirmed"}).status_code == 404


def test_confirmation_does_not_verify(client):
    body = _investigate(client, memory=False)
    client.post(f"/api/suggestions/{body['suggestion_id']}/feedback", json={"item_ref": "H1", "verdict": "confirmed", "evidence": "scope"})
    inc = client.get(f"/api/incidents/{body['incident_code']}").json()["incident"]
    assert inc["verification_status"] == "engineer_reported"
    assert inc["label"] == "ENGINEER-REPORTED"


def test_learning_loop_correction_recalled_later(client, fake_hs, fake_llm):
    client.post("/api/memory/seed")
    body = _investigate(client)
    client.post(f"/api/suggestions/{body['suggestion_id']}/feedback",
                json={"item_ref": body["confirmed_root_causes"][0]["id"], "verdict": "corrected", "engineer_text": CORRECTION})
    second = client.post("/api/investigate", json={"incident": {**BROWNOUT_PAYLOAD, "title": "Brownout during Wi-Fi TX on the bench"},
                                                   "memory": True}).json()
    notes = second["engineer_feedback"]
    assert any(n["source_key"] == "INC-0001-feedback-01" and n["engineer_text"] == CORRECTION and n["label"] == "ENGINEER-REPORTED" for n in notes)
    assert "INC-0001-feedback-01" in fake_llm.calls[-1][1]
