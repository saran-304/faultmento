import asyncio
import threading
from types import SimpleNamespace

from sqlmodel import select

from app.config import Settings
from app.models import MemorySync
from app.services.hindsight_service import HindsightError, HindsightService

from .conftest import BROWNOUT_PAYLOAD


class _FakeClient:
    """Mimics the async methods of hindsight_client.Hindsight 1.3.2 that the adapter uses."""

    def __init__(self):
        self.calls = []
        self.banks = SimpleNamespace(list_banks=self._list_banks)
        self.bank_exists = False

    async def _list_banks(self, q=None, _request_timeout=None):
        banks = [SimpleNamespace(bank_id=q, fact_count=7, name="x")] if self.bank_exists else []
        return SimpleNamespace(banks=banks)

    async def acreate_bank(self, **kw):
        self.calls.append(("create_bank", kw))
        self.bank_exists = True

    async def aretain(self, **kw):
        self.calls.append(("retain", kw))
        return SimpleNamespace(success=True, items_count=1)

    async def arecall(self, **kw):
        self.calls.append(("recall", kw))
        r = SimpleNamespace(id="u1", text="fact", type="world", context="c", metadata={"incident_code": "INC-S001"},
                            tags=["mcu:esp32"], document_id="INC-S001-report", occurred_start=None, mentioned_at=None)
        return SimpleNamespace(results=[r])


def _service():
    svc = HindsightService(Settings(hindsight_base_url="http://fake:8888", hindsight_bank_id="b1", _env_file=None))
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    svc._loop = loop
    svc._client = _FakeClient()
    return svc


def test_adapter_creates_bank_once_and_passes_retain_kwargs():
    svc = _service()
    svc.retain(document_id="INC-0001-report", content="hello", context="ctx", metadata={"a": 1, "b": None}, tags=["t"])
    svc.retain(document_id="INC-0001-step-01", content="hello2", context="ctx", metadata={}, tags=[])
    kinds = [c[0] for c in svc._client.calls]
    assert kinds.count("create_bank") == 1
    create_kw = svc._client.calls[0][1]
    assert create_kw["disposition_skepticism"] == 5 and create_kw["bank_id"] == "b1"
    retain_kw = svc._client.calls[1][1]
    assert retain_kw["document_id"] == "INC-0001-report"
    assert retain_kw["context"] == "ctx"
    assert retain_kw["metadata"] == {"a": "1"}  # strings only, None dropped
    assert retain_kw["retain_async"] is False
    assert "update_mode" not in retain_kw


def test_adapter_recall_normalises_and_scopes_by_mcu():
    svc = _service()
    svc._client.bank_exists = True
    res = svc.recall("brownout", mcu="ESP32")
    kw = [c for c in svc._client.calls if c[0] == "recall"][0][1]
    assert kw["tags"] == ["mcu:esp32"] and kw["types"] == ["world", "experience", "observation"]
    assert res[0]["document_id"] == "INC-S001-report" and res[0]["metadata"]["incident_code"] == "INC-S001"


def test_not_configured_raises():
    svc = HindsightService(Settings(hindsight_base_url="", _env_file=None))
    try:
        svc.recall("x")
        raise AssertionError("expected HindsightError")
    except HindsightError:
        pass


def test_retain_event_document_ids_and_metadata(client, fake_hs):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    call = fake_hs.retain_calls[0]
    assert call["document_id"] == "INC-0001-report"
    assert call["context"] == "Bench engineer report for incident INC-0001"
    assert all(isinstance(v, str) for v in call["metadata"].values())
    assert call["metadata"]["incident_code"] == "INC-0001"
    assert call["metadata"]["mcu"] == "ESP32" and call["metadata"]["synthetic"] == "false"
    assert "INC-0001" in call["content"] and "rev C" in call["content"] and "1.4.2" in call["content"]
    assert "mcu:esp32" in call["tags"]


def test_sync_row_on_success_and_failure(client, fake_hs, session):
    client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    fake_hs.fail_retain = True
    r = client.post("/api/incidents", json=BROWNOUT_PAYLOAD)
    assert r.json()["memory_sync"]["status"] == "failed"
    rows = {m.document_id: m for m in session.exec(select(MemorySync)).all()}
    assert rows["INC-0001-report"].status == "retained" and rows["INC-0001-report"].retained_at
    assert rows["INC-0002-report"].status == "failed" and rows["INC-0002-report"].attempts == 1
    assert "fake hindsight down" in rows["INC-0002-report"].last_error
    # retry succeeds once the service is back, same document id
    fake_hs.fail_retain = False
    out = client.post("/api/memory/sync/retry").json()
    assert out == {"attempted": 1, "retained": 1, "failed": 0}
    session.expire_all()
    row = session.exec(select(MemorySync).where(MemorySync.document_id == "INC-0002-report")).first()
    assert row.status == "retained" and row.attempts == 2


def test_recall_mapping_unmapped_never_incident(client, fake_hs, fake_llm):
    client.post("/api/memory/seed")
    fake_hs.recall_results = [
        {"id": "a", "text": "S001 resolution", "type": "world", "metadata": {"incident_code": "INC-S001", "mcu": "ESP32"},
         "tags": [], "document_id": "INC-S001-resolution", "context": None},
        {"id": "b", "text": "S002 by doc id only", "type": "world", "metadata": {}, "tags": [],
         "document_id": "INC-S002-step-01", "context": None},
        {"id": "c", "text": "an observation with no source", "type": "observation", "metadata": {}, "tags": [],
         "document_id": None, "context": None},
        {"id": "d", "text": "made-up incident", "type": "world", "metadata": {"incident_code": "INC-9999"}, "tags": [],
         "document_id": "INC-9999-report", "context": None},
    ]
    fake_llm.brief = {**fake_llm.brief, "similar_incidents": [{"incident_code": "INC-9999", "why_similar": "fake"}]}
    r = client.post("/api/investigate", json={"incident": BROWNOUT_PAYLOAD, "memory": True}).json()
    codes = [c["code"] for c in r["similar_incidents"]]
    assert set(codes) == {"INC-S001", "INC-S002"}
    assert r["memories_retrieved"] == 4 and r["memories_included"] == 2
    assert {m["memory_id"] for m in r["memory_only_facts"]} == {"c", "d"}
    assert all(m["incident_code"] is None for m in r["memory_only_facts"])
