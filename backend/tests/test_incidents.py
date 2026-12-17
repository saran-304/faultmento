from sqlmodel import Session, create_engine, select

from app.models import Incident

from .conftest import BROWNOUT_PAYLOAD


def test_create_incident_via_api(client, fake_hs):
    r = client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["incident"]["code"] == "INC-0001"
    assert body["incident"]["parse_quality"] == "full"
    assert body["incident"]["parsed_fault"]["fault_type"] == "brownout"
    assert body["memory_sync"]["document_id"] == "INC-0001-report"
    assert body["memory_sync"]["status"] == "retained"
    r2 = client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    assert r2.json()["incident"]["code"] == "INC-0002"


def test_validation_error(client):
    r = client.post("/api/incidents", json={**BROWNOUT_PAYLOAD, "mcu": "AVR"})
    assert r.status_code == 422 or r.status_code == 400


def test_get_and_list(client):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    assert client.get("/api/incidents/INC-0001").status_code == 200
    assert client.get("/api/incidents/1").json()["incident"]["code"] == "INC-0001"
    assert client.get("/api/incidents/INC-9999").status_code == 404
    lst = client.get("/api/incidents", params={"mcu": "ESP32"}).json()
    assert len(lst) == 1
    assert client.get("/api/incidents", params={"mcu": "STM32"}).json() == []


def test_sqlite_persists_across_sessions(client, tmp_path):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    # a brand-new engine on the same file sees the row
    eng = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(eng) as s:
        inc = s.exec(select(Incident).where(Incident.code == "INC-0001")).first()
        assert inc is not None and inc.fw_version == "1.4.2"


def test_add_step_and_resolve(client, fake_hs):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    r = client.post("/api/incidents/INC-0001/steps", json={"action": "Swap cable", "result": "no change",
                                                         "hypothesis": "cable", "hypothesis_outcome": "ruled_out"})
    assert r.status_code == 201
    assert r.json()["memory_sync"]["document_id"] == "INC-0001-step-01"
    bad = client.post("/api/incidents/INC-0001/resolve", json={"root_cause": "x", "fix": "y", "status": "verified"})
    assert bad.status_code == 400
    ok = client.post("/api/incidents/INC-0001/resolve", json={"root_cause": "x", "fix": "y", "status": "verified",
                                                            "verification_evidence": "scope ok", "approved_by": "Lead"})
    assert ok.status_code == 201
    assert ok.json()["incident"]["verification_status"] == "verified"
    assert "INC-0001-resolution" in fake_hs.docs
    assert client.post("/api/incidents/INC-0001/resolve", json={"root_cause": "x", "fix": "y", "status": "engineer_reported"}).status_code == 409
