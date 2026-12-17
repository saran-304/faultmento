import json
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from ..database import get_session
from ..deps import get_hindsight
from ..errors import api_error
from ..models import Feedback, Incident, InvestigationStep, MemorySync, Resolution, Suggestion, utcnow
from ..schemas import IncidentCreate, ResolveRequest, StepCreate
from ..services.evidence_service import incident_label, recompute_incident_status, resolution_is_verified
from ..services.incident_service import create_incident, get_incident
from ..services.memory_sync import feedback_doc, report_doc, resolution_doc, step_doc, sync_event

router = APIRouter()


def _sync_dict(row: Optional[MemorySync]) -> Optional[dict]:
    if row is None:
        return None
    return {
        "document_id": row.document_id, "status": row.status, "attempts": row.attempts,
        "last_error": row.last_error, "retained_at": row.retained_at, "event_kind": row.event_kind,
    }


def incident_summary(session: Session, inc: Incident) -> dict:
    res = session.exec(select(Resolution).where(Resolution.incident_id == inc.id)).first()
    d = inc.model_dump()
    d["parsed_fault"] = json.loads(inc.parsed_fault or "{}")
    d["label"] = incident_label(res)
    return d


def _sync_for(session: Session, doc_id: str) -> Optional[dict]:
    return _sync_dict(session.exec(select(MemorySync).where(MemorySync.document_id == doc_id)).first())


@router.post("/incidents", status_code=201)
def create(payload: IncidentCreate, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    inc, row = create_incident(session, hs, payload)
    return {"incident": incident_summary(session, inc), "memory_sync": _sync_dict(row)}


@router.get("/incidents")
def list_incidents(
    mcu: Optional[str] = None,
    status: Optional[str] = Query(None, description="verified | engineer_reported | unverified | open | resolved"),
    synthetic: Optional[bool] = None,
    session: Session = Depends(get_session),
):
    q = select(Incident)
    if mcu:
        q = q.where(Incident.mcu == mcu.upper())
    if status in ("verified", "engineer_reported", "unverified"):
        q = q.where(Incident.verification_status == status)
    elif status in ("open", "resolved"):
        q = q.where(Incident.resolution_status == status)
    if synthetic is not None:
        q = q.where(Incident.synthetic == synthetic)
    rows = session.exec(q.order_by(Incident.created_at.desc(), Incident.id.desc())).all()
    return [incident_summary(session, i) for i in rows]


def _require(session: Session, ref: str) -> Incident:
    inc = get_incident(session, ref)
    if inc is None:
        raise api_error(404, "not_found", f"Incident {ref} not found")
    return inc


@router.get("/incidents/{incident_id}")
def get_one(incident_id: str, session: Session = Depends(get_session)):
    inc = _require(session, incident_id)
    steps = session.exec(select(InvestigationStep).where(InvestigationStep.incident_id == inc.id).order_by(InvestigationStep.seq)).all()
    res = session.exec(select(Resolution).where(Resolution.incident_id == inc.id)).first()
    sugs = session.exec(select(Suggestion).where(Suggestion.incident_id == inc.id).order_by(Suggestion.id)).all()
    fbs = session.exec(select(Feedback).where(Feedback.incident_id == inc.id).order_by(Feedback.seq)).all()
    return {
        "incident": incident_summary(session, inc),
        "report_sync": _sync_for(session, report_doc(inc.code)),
        "steps": [{**s.model_dump(), "document_id": step_doc(inc.code, s.seq), "sync": _sync_for(session, step_doc(inc.code, s.seq))} for s in steps],
        "resolution": (
            {**res.model_dump(), "verified": resolution_is_verified(res), "document_id": resolution_doc(inc.code),
             "sync": _sync_for(session, resolution_doc(inc.code))}
            if res else None
        ),
        "suggestions": [
            {k: v for k, v in s.model_dump().items() if k not in ("brief_json", "retrieved_refs")} for s in sugs
        ],
        "feedback": [{**f.model_dump(), "document_id": feedback_doc(inc.code, f.seq), "sync": _sync_for(session, feedback_doc(inc.code, f.seq))} for f in fbs],
    }


@router.post("/incidents/{incident_id}/steps", status_code=201)
def add_step(incident_id: str, payload: StepCreate, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    inc = _require(session, incident_id)
    seqs = session.exec(select(InvestigationStep.seq).where(InvestigationStep.incident_id == inc.id)).all()
    st = InvestigationStep(incident_id=inc.id, seq=(max(seqs) + 1) if seqs else 1, **payload.model_dump())
    session.add(st)
    session.commit()
    session.refresh(st)
    recompute_incident_status(session, inc)
    session.commit()
    row, _ = sync_event(session, hs, "step", st.id)
    return {"step": st.model_dump(), "memory_sync": _sync_dict(row)}


@router.post("/incidents/{incident_id}/resolve", status_code=201)
def resolve(incident_id: str, payload: ResolveRequest, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    inc = _require(session, incident_id)
    if payload.status == "verified" and (not payload.verification_evidence.strip() or not (payload.approved_by or "").strip()):
        raise api_error(400, "validation_error", "A verified resolution requires verification_evidence and approved_by.")
    existing = session.exec(select(Resolution).where(Resolution.incident_id == inc.id)).first()
    if existing:
        raise api_error(409, "conflict", f"{inc.code} already has a resolution.")
    res = Resolution(incident_id=inc.id, approved_at=utcnow() if payload.approved_by else None, **payload.model_dump())
    session.add(res)
    session.commit()
    session.refresh(res)
    recompute_incident_status(session, inc)
    session.commit()
    row, _ = sync_event(session, hs, "resolution", res.id)
    return {"resolution": res.model_dump(), "incident": incident_summary(session, inc), "memory_sync": _sync_dict(row)}
