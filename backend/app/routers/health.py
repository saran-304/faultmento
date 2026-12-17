import time

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlmodel import Session

from ..database import get_session
from ..deps import get_hindsight, get_llm
from ..services.hindsight_service import HindsightError

router = APIRouter()
_cache: dict = {"t": 0.0, "value": None, "hs": None}


@router.get("/health")
def health(session: Session = Depends(get_session), hs=Depends(get_hindsight), llm=Depends(get_llm)):
    try:
        session.exec(text("SELECT 1"))
        db = "ok"
    except Exception:  # noqa: BLE001
        db = "error"
    if not hs.configured:
        hstatus = "not_configured"
    elif _cache["hs"] is hs and time.time() - _cache["t"] < 10 and _cache["value"]:
        hstatus = _cache["value"]
    else:
        try:
            hs.ping()
            hstatus = "ok"
        except HindsightError:
            hstatus = "unavailable"
        _cache.update(t=time.time(), value=hstatus, hs=hs)
    return {
        "status": "ok" if db == "ok" else "degraded",
        "database": db,
        "hindsight": hstatus,
        "groq": "configured" if llm.configured else "not_configured",
        "bank_id": getattr(hs, "bank_id", None),
    }
