"""Request/response schemas and the LLM output schema."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .services.log_parser import ParsedFault

Label = Literal["VERIFIED", "ENGINEER-REPORTED", "AI HYPOTHESIS"]


# ----------------------------------------------------------------- requests
class IncidentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    mcu: Literal["ESP32", "STM32"]
    mcu_variant: Optional[str] = None
    board_rev: str = ""
    fw_version: str = ""
    conditions: str = ""
    observations: str = ""
    raw_log: str = ""
    production_lot: Optional[str] = None


class StepCreate(BaseModel):
    action: str = Field(min_length=1)
    result: str = ""
    hypothesis: Optional[str] = None
    hypothesis_outcome: Optional[Literal["supported", "ruled_out", "inconclusive"]] = None
    author_role: str = "Engineer"


class InvestigateRequest(BaseModel):
    incident_id: Optional[str] = None  # numeric id or code
    incident: Optional[IncidentCreate] = None
    memory: bool = True
    allow_fallback_off: bool = False


class FeedbackCreate(BaseModel):
    item_ref: str = Field(min_length=1)
    verdict: Literal["confirmed", "corrected"]
    engineer_text: str = ""
    evidence: Optional[str] = None
    author_role: str = "Engineer"


class ResolveRequest(BaseModel):
    root_cause: str = Field(min_length=1)
    fix: str = Field(min_length=1)
    verification_evidence: str = ""
    approved_by: Optional[str] = None
    status: Literal["verified", "engineer_reported"]


class ReflectRequest(BaseModel):
    query: str = Field(min_length=1)


# ----------------------------------------------------------------- LLM output
class LLMSimilar(BaseModel):
    incident_code: str
    why_similar: str = ""


class LLMHypothesis(BaseModel):
    id: str = ""
    statement: str
    reasoning: str = ""
    cites: list[str] = Field(default_factory=list)


class LLMRuledOut(BaseModel):
    statement: str
    cites: list[str] = Field(default_factory=list)


class LLMStep(BaseModel):
    order: int = 0
    action: str
    expected_signal: str = ""
    cites: list[str] = Field(default_factory=list)


class LLMBrief(BaseModel):
    failure_summary: str
    log_findings: list[str] = Field(default_factory=list)
    similar_incidents: list[LLMSimilar] = Field(default_factory=list)
    hypotheses: list[LLMHypothesis] = Field(default_factory=list)
    ruled_out_previously: list[LLMRuledOut] = Field(default_factory=list)
    debugging_steps: list[LLMStep] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"] = "low"
    uncertainty: str = ""

    @field_validator("confidence", mode="before")
    @classmethod
    def _lower(cls, v):
        return v.lower() if isinstance(v, str) else v


# ----------------------------------------------------------------- response
class EvidenceRef(BaseModel):
    key: str
    label: Label


class Finding(BaseModel):
    id: str  # feedback target id
    text: str
    detail: str = ""
    label: Label
    cites: list[EvidenceRef] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class IncidentCard(BaseModel):
    code: str
    title: str
    mcu: str
    board_rev: str
    fw_version: str
    label: Label
    synthetic: bool
    why_similar: str = ""
    resolution_status: str


class RootCause(BaseModel):
    id: str
    incident_code: str
    root_cause: str
    fix: str
    verification_evidence: str
    approved_by: Optional[str]
    label: Label
    source_key: str


class RuledOut(BaseModel):
    id: str
    statement: str
    label: Label
    source: str  # e.g. "ruled out in INC-S001 step 2"
    source_key: Optional[str] = None
    from_llm: bool = False


class EngineerNote(BaseModel):
    incident_code: str
    source_key: str
    verdict: str
    engineer_text: str
    item_text: str = ""
    label: Label


class RecalledMemory(BaseModel):
    memory_id: str
    text: str
    type: Optional[str]
    document_id: Optional[str]
    incident_code: Optional[str]
    mapped: bool
    included: bool
    cited: bool


class ErrorInformation(BaseModel):
    parsed: ParsedFault
    log_findings: list[Finding]


class InvestigationResponse(BaseModel):
    suggestion_id: int
    incident_id: int
    incident_code: str
    memory_mode: Literal["off", "on"]
    memory_status: str
    memory_error: Optional[str] = None
    memory_notice: Optional[str] = None
    memories_retrieved: int
    memories_included: int
    memories_cited_valid: int
    model: str
    synthetic_data_present: bool

    failure_summary: Finding
    error_information: ErrorInformation
    similar_incidents: list[IncidentCard]
    confirmed_root_causes: list[RootCause]
    ruled_out_hypotheses: list[RuledOut]
    hypotheses: list[Finding]
    debugging_steps: list[Finding]
    engineer_feedback: list[EngineerNote]
    confidence: str
    uncertainty: str
    supporting_evidence: list[RecalledMemory]
    memory_only_facts: list[RecalledMemory]
    feedback_targets: list[str]
