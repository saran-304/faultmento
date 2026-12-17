"""SQLite tables (source of truth). All timestamps are UTC."""
from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


class Incident(SQLModel, table=True):
    __tablename__ = "incidents"
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True)
    title: str
    mcu: str  # ESP32 | STM32
    mcu_variant: Optional[str] = None
    board_rev: str = ""
    fw_version: str = ""
    conditions: str = ""
    observations: str = ""
    raw_log: str = ""
    parsed_fault: str = "{}"  # JSON
    parse_quality: str = "unparsed"  # full | partial | unparsed
    pattern_tag: Optional[str] = None
    production_lot: Optional[str] = None
    resolution_status: str = "open"  # open | resolved
    verification_status: str = "unverified"  # verified | engineer_reported | unverified
    synthetic: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    observed_at: Optional[datetime] = None


class InvestigationStep(SQLModel, table=True):
    __tablename__ = "investigation_steps"
    id: Optional[int] = Field(default=None, primary_key=True)
    incident_id: int = Field(foreign_key="incidents.id", index=True)
    seq: int
    action: str
    result: str = ""
    hypothesis: Optional[str] = None
    hypothesis_outcome: Optional[str] = None  # supported | ruled_out | inconclusive
    author_role: str = "Engineer"
    created_at: datetime = Field(default_factory=utcnow)


class Resolution(SQLModel, table=True):
    __tablename__ = "resolutions"
    id: Optional[int] = Field(default=None, primary_key=True)
    incident_id: int = Field(foreign_key="incidents.id", unique=True)
    root_cause: str
    fix: str
    verification_evidence: str = ""
    status: str = "engineer_reported"  # verified | engineer_reported
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None


class Suggestion(SQLModel, table=True):
    __tablename__ = "suggestions"
    id: Optional[int] = Field(default=None, primary_key=True)
    incident_id: int = Field(foreign_key="incidents.id", index=True)
    memory_mode: str  # off | on
    model: str
    temperature: float
    prompt_version: str
    brief_json: str = "{}"
    memories_retrieved: int = 0
    memories_included: int = 0
    memories_cited_valid: int = 0
    memory_status: str = "not_requested"  # not_requested | ok | unavailable | error
    memory_error: Optional[str] = None
    retrieved_refs: str = "[]"
    created_at: datetime = Field(default_factory=utcnow)


class Feedback(SQLModel, table=True):
    __tablename__ = "feedback"
    id: Optional[int] = Field(default=None, primary_key=True)
    suggestion_id: int = Field(foreign_key="suggestions.id", index=True)
    incident_id: int = Field(foreign_key="incidents.id", index=True)
    item_ref: str
    item_text: str = ""  # snapshot of the finding the feedback refers to
    verdict: str  # confirmed | corrected
    engineer_text: str = ""
    evidence: Optional[str] = None
    author_role: str = "Engineer"
    seq: int
    created_at: datetime = Field(default_factory=utcnow)


class MemorySync(SQLModel, table=True):
    __tablename__ = "memory_sync"
    id: Optional[int] = Field(default=None, primary_key=True)
    event_kind: str  # report | step | resolution | feedback
    source_table: str
    source_id: int
    document_id: str = Field(index=True, unique=True)
    status: str = "pending"  # pending | retained | failed
    attempts: int = 0
    last_error: Optional[str] = None
    retained_at: Optional[datetime] = None
