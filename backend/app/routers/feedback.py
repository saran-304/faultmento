from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from ..database import get_session
from ..deps import get_hindsight
from ..errors import api_error
from ..models import Feedback, Incident, Suggestion
from ..schemas import FeedbackCreate
from ..services.evidence_service import recompute_incident_status
from ..services.investigation_service import item_text_for
from ..services.memory_sync import sync_event

router = APIRouter()


@router.post("/suggestions/{suggestion_id}/feedback", status_code=201)
def give_feedback(suggestion_id: int, payload: FeedbackCreate, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    sug = session.get(Suggestion, suggestion_id)
    if sug is None:
        raise api_error(404, "not_found", f"Suggestion {suggestion_id} not found")
    if payload.verdict == "corrected" and not payload.engineer_text.strip():
        raise api_error(400, "validation_error", "A correction requires the engineer's text.")
    item_text = item_text_for(sug, payload.item_ref)
    if item_text is None:
        raise api_error(400, "validation_error", f"Unknown item_ref '{payload.item_ref}' for this suggestion.")
    inc = session.get(Incident, sug.incident_id)
    seqs = session.exec(select(Feedback.seq).where(Feedback.incident_id == inc.id)).all()
    fb = Feedback(
        suggestion_id=sug.id, incident_id=inc.id, item_ref=payload.item_ref, item_text=item_text,
        verdict=payload.verdict, engineer_text=payload.engineer_text,  # stored verbatim
        evidence=payload.evidence, author_role=payload.author_role, seq=(max(seqs) + 1) if seqs else 1,
    )
    session.add(fb)
    session.commit()
    session.refresh(fb)
    recompute_incident_status(session, inc)
    session.commit()
    row, outcome = sync_event(session, hs, "feedback", fb.id)
    return {
        "feedback_id": fb.id,
        "retention_status": row.status,
        "document_id": row.document_id,
        "error": row.last_error if row.status != "retained" else None,
    }
