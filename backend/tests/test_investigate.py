from .conftest import BROWNOUT_PAYLOAD


def test_memory_off_never_recalls(client, fake_hs, fake_llm):
    client.post("/api/memory/seed")
    fake_hs.recall_calls.clear()
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": False})
    assert r.status_code == 200, r.text
    body = r.json()
    assert fake_hs.recall_calls == []
    assert body["memory_mode"] == "off" and body["memory_status"] == "not_requested"
    assert body["memories_retrieved"] == 0 and body["memories_included"] == 0 and body["memories_cited_valid"] == 0
    assert body["similar_incidents"] == [] and body["confirmed_root_causes"] == []
    labels = [body["failure_summary"]["label"]] + [f["label"] for f in body["hypotheses"] + body["debugging_steps"]]
    assert set(labels) == {"AI HYPOTHESIS"}
    assert "none provided (memory OFF)" in fake_llm.calls[-1][1]


def test_memory_on_recalls_once_and_counts_match(client, fake_hs, fake_llm):
    client.post("/api/memory/seed")
    fake_hs.recall_calls.clear()
    fake_llm.brief = {
        **fake_llm.brief,
        "similar_incidents": [{"incident_code": "INC-S001", "why_similar": "same symptom"}],
        "hypotheses": [{"id": "H1", "statement": "Rail sag", "reasoning": "r", "cites": ["INC-S001", "INC-S001-resolution"]}],
        "ruled_out_previously": [{"statement": "Wi-Fi driver regression", "cites": ["INC-S001-step-01"]}],
    }
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": True})
    body = r.json()
    assert len(fake_hs.recall_calls) == 1
    assert body["memory_status"] == "ok"
    assert body["memories_retrieved"] == len(body["supporting_evidence"]) + len(body["memory_only_facts"])
    assert body["memories_included"] == len(body["supporting_evidence"])
    assert body["memories_cited_valid"] == sum(1 for e in body["supporting_evidence"] if e["cited"])
    assert body["memories_cited_valid"] >= 1
    codes = [c["code"] for c in body["similar_incidents"]]
    assert codes[0] == "INC-S001"
    s001 = body["similar_incidents"][0]
    assert s001["label"] == "VERIFIED" and s001["synthetic"] is True
    causes = {c["incident_code"]: c for c in body["confirmed_root_causes"]}
    assert "INC-S001" in causes and causes["INC-S001"]["label"] == "VERIFIED"
    ro = [x for x in body["ruled_out_hypotheses"] if not x["from_llm"]]
    assert any("Wi-Fi driver regression" in x["statement"] and x["source"] == "ruled out in INC-S001 step 1" for x in ro)
    # only ESP32 incidents are mapped
    assert all(c["mcu"] == "ESP32" for c in body["similar_incidents"])
    # S003 (engineer reported) shows its own label if retrieved
    for c in body["similar_incidents"]:
        if c["code"] == "INC-S003":
            assert c["label"] == "ENGINEER-REPORTED"
    assert "[INC-S001]" in fake_llm.calls[-1][1]


def test_memory_unavailable_no_fallback_returns_502(client, fake_hs):
    fake_hs.fail_recall = True
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": True})
    assert r.status_code == 502
    assert r.json()["detail"]["error_code"] == "memory_unavailable"


def test_memory_unavailable_with_fallback_is_explicit(client, fake_hs, fake_llm):
    client.post("/api/memory/seed")
    fake_hs.fail_recall = True
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": True, "allow_fallback_off": True})
    assert r.status_code == 200
    body = r.json()
    assert body["memory_status"] == "unavailable"
    assert body["memory_notice"] == "Memory unavailable — this investigation used no history"
    assert body["memories_retrieved"] == 0 and body["similar_incidents"] == [] and body["confirmed_root_causes"] == []
    assert "none provided (memory OFF)" in fake_llm.calls[-1][1]


def test_llm_failure_is_502_not_fake(client, fake_llm):
    fake_llm.fail = True
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": False})
    assert r.status_code == 502 and r.json()["detail"]["error_code"] == "llm_error"


def test_llm_not_configured_is_502(client, fake_llm):
    fake_llm.configured = False
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": False})
    assert r.status_code == 502


def test_health_never_leaks(client):
    h = client.get("/api/health").json()
    assert h["database"] == "ok" and h["hindsight"] == "ok" and h["groq"] == "configured"
    assert "key" not in str(h).lower()
