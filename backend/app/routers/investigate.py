from fastapi import APIRouter, Depends
from sqlmodel import Session

from ..database import get_session
from ..deps import get_hindsight, get_llm
from ..errors import api_error
from ..schemas import InvestigateRequest, InvestigationResponse
from ..services.incident_service import create_incident, get_incident
from ..services.investigation_service import MemoryUnavailableError, investigate
from ..services.llm_service import LLMError

router = APIRouter()


@router.post("/investigate", response_model=InvestigationResponse)
def run_investigation(req: InvestigateRequest, session: Session = Depends(get_session), hs=Depends(get_hindsight), llm=Depends(get_llm)):
    if not llm.configured:
        raise api_error(502, "llm_not_configured", "GROQ_API_KEY is not configured; no analysis was produced.")
    if req.incident_id:
        inc = get_incident(session, req.incident_id)
        if inc is None:
            raise api_error(404, "not_found", f"Incident {req.incident_id} not found")
    elif req.incident:
        inc, _ = create_incident(session, hs, req.incident)
    else:
        raise api_error(400, "validation_error", "Provide incident_id or incident.")
    try:
        return investigate(session, hs, llm, inc, memory=req.memory, allow_fallback_off=req.allow_fallback_off)
    except MemoryUnavailableError as e:
        raise api_error(
            502, "memory_unavailable",
            f"Memory unavailable — no investigation was run (incident {inc.code} was saved). Detail: {e}",
        ) from None
    except LLMError as e:
        raise api_error(502, "llm_error", str(e)) from None
