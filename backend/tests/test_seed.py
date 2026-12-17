from sqlmodel import func, select

from app.models import Incident, MemorySync


def test_seed_idempotent(client, fake_hs, session):
    first = client.post("/api/memory/seed").json()
    assert first["created"] == 12 and first["skipped"] == 0 and first["events_failed"] == 0
    n_events = first["events_retained"]
    assert n_events == len(fake_hs.retain_calls) and n_events > 12
    second = client.post("/api/memory/seed").json()
    assert second["created"] == 0 and second["skipped"] == 12
    assert second["events_retained"] == 0 and second["events_already_retained"] == n_events
    assert len(fake_hs.retain_calls) == n_events  # nothing re-retained
    assert session.exec(select(func.count()).select_from(Incident)).one() == 12
    assert session.exec(select(func.count()).select_from(MemorySync)).one() == n_events


def test_seed_labels_and_synthetic(client, session):
    client.post("/api/memory/seed")
    rows = session.exec(select(Incident)).all()
    assert all(r.synthetic and r.title.startswith("[SYNTHETIC]") for r in rows)
    assert sum(r.verification_status == "verified" for r in rows) == 7
    assert sum(r.verification_status == "engineer_reported" for r in rows) == 5
    s001 = session.exec(select(Incident).where(Incident.code == "INC-S001")).one()
    assert s001.parse_quality == "full"


def test_seed_partial_failure_then_retry(client, fake_hs):
    fake_hs.fail_retain = True
    first = client.post("/api/memory/seed").json()
    assert first["created"] == 12 and first["events_retained"] == 0 and first["events_failed"] > 0
    fake_hs.fail_retain = False
    second = client.post("/api/memory/seed").json()
    assert second["created"] == 0 and second["events_retained"] == first["events_failed"] and second["events_failed"] == 0
    status = client.get("/api/memory/status").json()
    assert status["events_retained_by_faultmemento"]["failed"] == 0
