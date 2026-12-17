"""Live end-to-end demo runbook (§18 steps 1-5) against real Groq + Hindsight.

Runs only with: pytest -m live   and GROQ_API_KEY + a reachable Hindsight configured in .env.
Uses a fresh bank id per run (never deletes banks) and a temp SQLite file.
"""
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, create_engine

from app import database
from app.config import Settings
from app.deps import get_hindsight, get_llm
from app.main import create_app
from app.services.hindsight_service import HindsightError, HindsightService
from app.services.llm_service import GroqLLM

from .conftest import BROWNOUT_PAYLOAD

pytestmark = pytest.mark.live

CORRECTION = ("The power delivery issue was already fixed on this board revision. In this case, the bench "
              "supply current limit was the confirmed cause.")


@pytest.fixture(scope="module")
def live_client(tmp_path_factory):
    settings = Settings()
    if not settings.groq_configured:
        pytest.skip("GROQ_API_KEY not configured")
    bank = f"faultmemento-livetest-{uuid.uuid4().hex[:8]}"
    hs = HindsightService(settings.model_copy(update={"hindsight_bank_id": bank}))
    try:
        hs.ping()
    except HindsightError as e:
        pytest.skip(f"Hindsight not reachable: {e}")
    llm = GroqLLM(settings)
    eng = create_engine(f"sqlite:///{tmp_path_factory.mktemp('live') / 'live.db'}", connect_args={"check_same_thread": False})
    database.set_engine(eng)
    SQLModel.metadata.create_all(eng)
    app = create_app(check_hindsight=False)
    app.dependency_overrides[get_hindsight] = lambda: hs
    app.dependency_overrides[get_llm] = lambda: llm
    with TestClient(app) as c:
        yield c
    database.set_engine(None)


def test_demo_runbook(live_client):
    c = live_client
    # 1. Memory OFF
    off = c.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": False})
    assert off.status_code == 200, off.text
    off = off.json()
    assert off["memories_retrieved"] == 0 and off["similar_incidents"] == []
    # 2. Seed
    t0 = time.monotonic()
    seed = c.post("/api/memory/seed").json()
    print(f"\nSEED: {seed} wall={time.monotonic() - t0:.1f}s")
    assert seed["events_failed"] == 0
    # 3. Memory ON on the same incident
    on = c.post("/api/investigate", json={"incident_id": off["incident_code"], "memory": True})
    assert on.status_code == 200, on.text
    on = on.json()
    print("ON similar:", [x["code"] for x in on["similar_incidents"]], "counts:", on["memories_retrieved"], on["memories_included"], on["memories_cited_valid"])
    assert on["memories_retrieved"] > 0
    assert {"INC-S001", "INC-S002"} & {x["code"] for x in on["similar_incidents"]}
    # 4. Correction
    target = on["confirmed_root_causes"][0]["id"] if on["confirmed_root_causes"] else "H1"
    fb = c.post(f"/api/suggestions/{on['suggestion_id']}/feedback",
                json={"item_ref": target, "verdict": "corrected", "engineer_text": CORRECTION, "author_role": "Bench engineer B"}).json()
    assert fb["retention_status"] == "retained", fb
    # 5. Similar new report -> correction recalled
    second = c.post("/api/investigate", json={"incident": {**BROWNOUT_PAYLOAD, "title": "Brownout during Wi-Fi TX on the bench"},
                                              "memory": True}).json()
    keys = [n["source_key"] for n in second["engineer_feedback"]]
    print("Second run engineer feedback:", keys)
    assert fb["document_id"] in keys, "correction was not recalled (reported honestly)"
