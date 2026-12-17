"""Turn SQLite events into immutable Hindsight documents and track retain status.

Flow: SQLite first (source of truth) -> memory_sync row (pending) -> synchronous retain ->
retained | failed. Deterministic document IDs make retries idempotent (Hindsight upserts by
document_id) without merging separate events.
"""
from __future__ import annotations

import json
from typing import Optional

from sqlmodel import Session, select

from ..models import Feedback, Incident, InvestigationStep, MemorySync, Resolution, utcnow
from . import log_parser
from .evidence_service import resolution_is_verified
from .hindsight_service import HindsightError


def report_doc(code: str) -> str:
    return f"{code}-report"


def step_doc(code: str, seq: int) -> str:
    return f"{code}-step-{seq:02d}"


def resolution_doc(code: str) -> str:
    return f"{code}-resolution"


def feedback_doc(code: str, seq: int) -> str:
    return f"{code}-feedback-{seq:02d}"


def _hw(inc: Incident) -> str:
    return f"{inc.mcu}, board rev {inc.board_rev or 'unknown'}, firmware {inc.fw_version or 'unknown'}"


def _base_meta(inc: Incident, kind: str, status: str) -> dict[str, str]:
    meta = {
        "incident_code": inc.code,
        "event_kind": kind,
        "mcu": inc.mcu,
        "board_rev": inc.board_rev or "",
        "fw_version": inc.fw_version or "",
        "status": status,
        "synthetic": "true" if inc.synthetic else "false",
    }
    if inc.pattern_tag:
        meta["pattern_tag"] = inc.pattern_tag
    if inc.production_lot:
        meta["production_lot"] = inc.production_lot
    return meta


def _tags(inc: Incident, status: str) -> list[str]:
    tags = [f"mcu:{inc.mcu.lower()}", f"rev:{(inc.board_rev or 'unknown').lower()}", f"status:{status}"]
    if inc.synthetic:
        tags.append("synthetic")
    return tags


def _prefix(inc: Incident) -> str:
    return "SYNTHETIC DEMO DATA. " if inc.synthetic else ""


def build_event(session: Session, kind: str, source_id: int) -> dict:
    if kind == "report":
        inc = session.get(Incident, source_id)
        pf = log_parser.ParsedFault.model_validate(json.loads(inc.parsed_fault or "{}"))
        content = (
            f"{_prefix(inc)}Incident {inc.code} on {_hw(inc)}: {inc.title}. "
            f"Conditions: {inc.conditions or 'not stated'}. "
            f"Log summary: {log_parser.summarize(pf)} "
            f"Observations: {inc.observations or 'none'}."
        )
        if inc.production_lot:
            content += f" Production lot {inc.production_lot}."
        return dict(
            document_id=report_doc(inc.code),
            content=content,
            context=f"Bench engineer report for incident {inc.code}",
            metadata=_base_meta(inc, "report", "unverified"),
            tags=_tags(inc, "unverified"),
            timestamp=inc.observed_at or inc.created_at,
        )
    if kind == "step":
        st = session.get(InvestigationStep, source_id)
        inc = session.get(Incident, st.incident_id)
        outcome = {"ruled_out": "RULED OUT", "supported": "SUPPORTED", "inconclusive": "INCONCLUSIVE"}.get(
            st.hypothesis_outcome or "", "not stated"
        )
        content = (
            f"{_prefix(inc)}Investigation step {st.seq} for {inc.code} ({_hw(inc)}): "
            f"Action: {st.action}. Result: {st.result or 'not recorded'}."
        )
        if st.hypothesis:
            content += f" Hypothesis tested: {st.hypothesis}. Outcome: {outcome}."
        content += f" Recorded by {st.author_role}; engineer-reported."
        meta = _base_meta(inc, "step", "engineer_reported")
        meta["step_seq"] = str(st.seq)
        if st.hypothesis_outcome:
            meta["hypothesis_outcome"] = st.hypothesis_outcome
        return dict(
            document_id=step_doc(inc.code, st.seq),
            content=content,
            context=f"Engineer investigation log for {inc.code}",
            metadata=meta,
            tags=_tags(inc, "engineer_reported"),
            timestamp=st.created_at,
        )
    if kind == "resolution":
        res = session.get(Resolution, source_id)
        inc = session.get(Incident, res.incident_id)
        verified = resolution_is_verified(res)
        status = "verified" if verified else "engineer_reported"
        head = "VERIFIED resolution" if verified else "ENGINEER-REPORTED resolution, not independently verified,"
        content = (
            f"{_prefix(inc)}{head} for {inc.code} ({_hw(inc)}): Root cause: {res.root_cause}. Fix: {res.fix}."
        )
        if res.verification_evidence:
            content += f" Verification evidence: {res.verification_evidence}."
        if res.approved_by:
            content += f" Approved by {res.approved_by}."
        ctx = (
            f"Verified resolution approved by {res.approved_by} for {inc.code}"
            if verified
            else f"Engineer-reported resolution for {inc.code}"
        )
        return dict(
            document_id=resolution_doc(inc.code),
            content=content,
            context=ctx,
            metadata=_base_meta(inc, "resolution", status),
            tags=_tags(inc, status),
            timestamp=res.approved_at,
        )
    if kind == "feedback":
        fb = session.get(Feedback, source_id)
        inc = session.get(Incident, fb.incident_id)
        word = "CORRECTION" if fb.verdict == "corrected" else "CONFIRMATION"
        content = (
            f"{_prefix(inc)}Engineer {word} on a FaultMemento suggestion for {inc.code} ({_hw(inc)}). "
        )
        if fb.item_text:
            content += f'The suggestion said: "{fb.item_text}". '
        content += f'Engineer ({fb.author_role}) wrote: "{fb.engineer_text}".'
        if fb.evidence:
            content += f" Evidence given: {fb.evidence}."
        content += " This was recorded by an engineer and is not independently verified."
        meta = _base_meta(inc, "feedback", "engineer_reported")
        meta["feedback_seq"] = str(fb.seq)
        meta["verdict"] = fb.verdict
        return dict(
            document_id=feedback_doc(inc.code, fb.seq),
            content=content,
            context=f"Engineer feedback on a FaultMemento suggestion for {inc.code}",
            metadata=meta,
            tags=_tags(inc, "engineer_reported"),
            timestamp=fb.created_at,
        )
    raise ValueError(f"unknown event kind {kind}")


SOURCE_TABLE = {"report": "incidents", "step": "investigation_steps", "resolution": "resolutions", "feedback": "feedback"}


def sync_event(session: Session, hindsight, kind: str, source_id: int, *, skip_if_retained: bool = True) -> tuple[MemorySync, str]:
    """Retain one event. Returns (row, outcome) where outcome is retained | failed | skipped."""
    ev = build_event(session, kind, source_id)
    row = session.exec(select(MemorySync).where(MemorySync.document_id == ev["document_id"])).first()
    if row is None:
        row = MemorySync(event_kind=kind, source_table=SOURCE_TABLE[kind], source_id=source_id, document_id=ev["document_id"])
        session.add(row)
        session.commit()
        session.refresh(row)
    elif skip_if_retained and row.status == "retained":
        return row, "skipped"

    row.attempts += 1
    try:
        if hindsight is None or not hindsight.configured:
            raise HindsightError("Hindsight is not configured.")
        hindsight.retain(
            document_id=ev["document_id"],
            content=ev["content"],
            context=ev["context"],
            metadata=ev["metadata"],
            tags=ev["tags"],
            timestamp=ev["timestamp"],
        )
        row.status = "retained"
        row.retained_at = utcnow()
        row.last_error = None
        outcome = "retained"
    except HindsightError as e:
        row.status = "failed"
        row.last_error = str(e)[:500]
        outcome = "failed"
    session.add(row)
    session.commit()
    session.refresh(row)
    return row, outcome


def retry_failed(session: Session, hindsight, limit: Optional[int] = None) -> dict:
    rows = session.exec(select(MemorySync).where(MemorySync.status != "retained")).all()
    if limit:
        rows = rows[:limit]
    out = {"attempted": 0, "retained": 0, "failed": 0}
    for r in rows:
        out["attempted"] += 1
        _, res = sync_event(session, hindsight, r.event_kind, r.source_id)
        out[res if res in out else "failed"] += 1
    return out
