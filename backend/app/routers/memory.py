from typing import Optional

from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from ..database import get_session
from ..deps import get_hindsight
from ..errors import api_error
from ..models import Incident, MemorySync
from ..schemas import ReflectRequest
from ..services.evidence_service import incident_label
from ..services.hindsight_service import HindsightError
from ..services.investigation_service import _code_of
from ..services.memory_sync import retry_failed

router = APIRouter(prefix="/memory")


def _map(session: Session, results: list[dict]) -> list[dict]:
    out = []
    for r in results:
        code = _code_of(r)
        inc = session.exec(select(Incident).where(Incident.code == code)).first() if code else None
        out.append({
            **r,
            "incident": (
                {"code": inc.code, "title": inc.title, "mcu": inc.mcu, "board_rev": inc.board_rev,
                 "synthetic": inc.synthetic, "verification_status": inc.verification_status}
                if inc else None
            ),
        })
    return out


@router.get("/status")
def status(session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    counts = {s: 0 for s in ("retained", "failed", "pending")}
    for st, n in session.exec(select(MemorySync.status, func.count()).group_by(MemorySync.status)).all():
        counts[st] = n
    out = {
        "configured": hs.configured,
        "connection": "not_configured",
        "api_version": None,
        "bank_id": hs.bank_id,
        "bank_exists": None,
        "hindsight_fact_count": None,  # only shown when the server reports it (BankListItem.fact_count)
        "error": None,
        "events_retained_by_faultmemento": counts,
    }
    if hs.configured:
        try:
            out["api_version"] = hs.ping().get("api_version")
            info = hs.bank_info()
            out["connection"] = "ok"
            out["bank_exists"] = info["exists"]
            out["hindsight_fact_count"] = info.get("fact_count")
        except HindsightError as e:
            out["connection"] = "failed"
            out["error"] = str(e)
    recent = session.exec(
        select(MemorySync).where(MemorySync.status == "retained").order_by(MemorySync.retained_at.desc(), MemorySync.id.desc()).limit(20)
    ).all()
    out["recent_events"] = [r.model_dump() for r in recent]
    problems = session.exec(select(MemorySync).where(MemorySync.status != "retained").order_by(MemorySync.id)).all()
    out["unretained_events"] = [r.model_dump() for r in problems]
    return out


@router.get("/recall")
def recall(q: str, mcu: Optional[str] = None, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    if not q.strip():
        raise api_error(400, "validation_error", "q is required")
    try:
        results = hs.recall(q, max_tokens=2048, budget="mid", mcu=mcu)
    except HindsightError as e:
        raise api_error(502, "memory_unavailable", str(e)) from None
    return {"query": q, "count": len(results), "results": _map(session, results)}


@router.post("/reflect")
def reflect(req: ReflectRequest, session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    try:
        r = hs.reflect(req.query)
    except HindsightError as e:
        raise api_error(502, "memory_unavailable", str(e)) from None
    return {"query": req.query, "text": r["text"], "based_on": _map(session, r["based_on"])}


@router.post("/seed")
def seed(session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    from seed.load_seed import load_seed

    return load_seed(session, hs)


@router.post("/sync/retry")
def retry(session: Session = Depends(get_session), hs=Depends(get_hindsight)):
    return retry_failed(session, hs)
