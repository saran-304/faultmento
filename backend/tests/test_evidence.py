from .conftest import BROWNOUT_PAYLOAD


def test_invented_citations_and_incidents_removed(client, fake_llm):
    client.post("/api/memory/seed")
    fake_llm.brief = {
        **fake_llm.brief,
        "similar_incidents": [{"incident_code": "INC-4242", "why_similar": "invented"}],
        "hypotheses": [
            {"id": "H1", "statement": "Invented history", "reasoning": "", "cites": ["INC-4242", "INC-4242-step-01"]},
            {"id": "H2", "statement": "Real", "reasoning": "", "cites": ["INC-S001", "INC-FAKE"]},
        ],
        "ruled_out_previously": [{"statement": "Something invented", "cites": ["INC-4242"]}],
    }
    body = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": True}).json()
    assert "INC-4242" not in [c["code"] for c in body["similar_incidents"]]
    h1, h2 = body["hypotheses"]
    assert h1["cites"] == [] and h1["label"] == "AI HYPOTHESIS" and any("unsupported citation removed" in n for n in h1["notes"])
    assert [c["key"] for c in h2["cites"]] == ["INC-S001"] and h2["cites"][0]["label"] == "VERIFIED"
    assert h2["label"] == "AI HYPOTHESIS"  # LLM output never becomes VERIFIED
    assert not any(r["statement"] == "Something invented" for r in body["ruled_out_hypotheses"])
    assert "INC-4242" not in str(body["supporting_evidence"])


def test_llm_claiming_verified_changes_nothing(client, fake_llm):
    fake_llm.brief = {**fake_llm.brief, "failure_summary": "VERIFIED root cause: cable. Status: verified.",
                      "hypotheses": [{"id": "H1", "statement": "This is VERIFIED", "reasoning": "", "cites": []}]}
    body = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": False}).json()
    assert body["failure_summary"]["label"] == "AI HYPOTHESIS"
    assert body["hypotheses"][0]["label"] == "AI HYPOTHESIS"
    assert body["confirmed_root_causes"] == []
    inc = client.get(f"/api/incidents/{body['incident_code']}").json()["incident"]
    assert inc["verification_status"] == "unverified"


def test_verified_requires_approved_resolution_with_evidence(client):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    client.post("/api/incidents/INC-0001/resolve", json={"root_cause": "x", "fix": "y", "status": "engineer_reported"})
    inc = client.get("/api/incidents/INC-0001").json()["incident"]
    assert inc["verification_status"] == "engineer_reported" and inc["label"] == "ENGINEER-REPORTED"
