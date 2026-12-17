"""Test setup: temp SQLite, fake Hindsight, fake Groq. No network."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

from app import database
from app.deps import get_hindsight, get_llm
from app.main import create_app
from app.schemas import LLMBrief
from app.services.hindsight_service import HindsightError
from app.services.llm_service import LLMError

FIXTURES = Path(__file__).parent / "fixtures" / "logs"


def fixture_log(name: str) -> str:
    return (FIXTURES / name).read_text()


class FakeHindsight:
    """In-memory stand-in for HindsightService with the same method signatures."""

    def __init__(self):
        self.configured = True
        self.bank_id = "test-bank"
        self.docs: dict[str, dict] = {}
        self.retain_calls: list[dict] = []
        self.recall_calls: list[str] = []
        self.fail_retain = False
        self.fail_recall = False
        self.recall_results: list[dict] | None = None  # None -> derive from stored docs

    def ping(self):
        return {"ok": True, "api_version": "fake"}

    def bank_info(self):
        return {"exists": True, "fact_count": None, "name": "fake"}

    def ensure_bank(self):
        return False

    def retain(self, *, document_id, content, context, metadata, tags, timestamp=None):
        self.retain_calls.append(dict(document_id=document_id, content=content, context=context, metadata=metadata, tags=tags))
        if self.fail_retain:
            raise HindsightError("ConnectionError: fake hindsight down")
        self.docs[document_id] = dict(content=content, context=context, metadata=metadata, tags=tags)
        return {"success": True}

    def recall(self, query, *, max_tokens=2048, budget="mid", mcu=None):
        self.recall_calls.append(query)
        if self.fail_recall:
            raise HindsightError("ConnectionError: fake hindsight down")
        if self.recall_results is not None:
            return list(self.recall_results)
        words = {w for w in re.findall(r"[a-z]{4,}", query.lower())}
        out = []
        for i, (doc, d) in enumerate(self.docs.items()):
            if mcu and d["metadata"].get("mcu") != mcu:
                continue
            overlap = len(words & set(re.findall(r"[a-z]{4,}", d["content"].lower())))
            if overlap:
                out.append((overlap, i, dict(id=f"m{i}", text=d["content"], type="world", context=d["context"],
                                             metadata=d["metadata"], tags=d["tags"], document_id=doc)))
        out.sort(key=lambda t: (-t[0], t[1]))  # rank by relevance like a real recall
        return [t[2] for t in out]

    def reflect(self, query, budget="low"):
        return {"text": "fake reflection", "based_on": []}


DEFAULT_BRIEF = {
    "failure_summary": "Brownout reset during Wi-Fi connect.",
    "log_findings": ["Brownout detector was triggered after wifi auth state"],
    "similar_incidents": [],
    "hypotheses": [{"id": "H1", "statement": "Supply rail sags during TX bursts", "reasoning": "timing", "cites": []}],
    "ruled_out_previously": [],
    "debugging_steps": [{"order": 1, "action": "Scope the 3.3 V rail during connect", "expected_signal": "dip", "cites": []}],
    "confidence": "medium",
    "uncertainty": "No rail measurement yet.",
}


class FakeLLM:
    def __init__(self):
        self.configured = True
        self.model = "fake-model"
        self.brief: dict = dict(DEFAULT_BRIEF)
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def generate(self, system, user, schema, temperature=0.2):
        self.calls.append((system, user))
        if self.fail:
            raise LLMError("fake llm failure")
        return schema.model_validate(self.brief), self.model


@pytest.fixture()
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    database.set_engine(eng)
    SQLModel.metadata.create_all(eng)
    yield eng
    database.set_engine(None)


@pytest.fixture()
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture()
def fake_hs():
    return FakeHindsight()


@pytest.fixture()
def fake_llm():
    return FakeLLM()


@pytest.fixture()
def client(engine, fake_hs, fake_llm):
    app = create_app(check_hindsight=False)
    app.dependency_overrides[get_hindsight] = lambda: fake_hs
    app.dependency_overrides[get_llm] = lambda: fake_llm
    with TestClient(app) as c:
        yield c


BROWNOUT_PAYLOAD = {
    "title": "Brownout during Wi-Fi connect",
    "mcu": "ESP32",
    "board_rev": "C",
    "fw_version": "1.4.2",
    "conditions": "Bench power supply, Wi-Fi connect",
    "observations": "Resets at auth",
    "raw_log": (FIXTURES / "esp32_brownout.txt").read_text(),
}
