"""Citation validation and status labels.

Labels come ONLY from SQLite records, never from the LLM:
- VERIFIED: a resolutions row with status=verified, approved_by and non-empty verification_evidence.
- ENGINEER-REPORTED: recorded by an engineer (report, step, engineer_reported resolution, feedback), not verified.
- AI HYPOTHESIS: anything the LLM produced (always, even when it cites verified incidents).
"""
from __future__ import annotations

from typing import Optional

from sqlmodel import Session, select

from ..models import Feedback, Incident, InvestigationStep, Resolution

VERIFIED = "VERIFIED"
ENGINEER = "ENGINEER-REPORTED"
AI = "AI HYPOTHESIS"


def resolution_is_verified(res: Optional[Resolution]) -> bool:
    return bool(
        res
        and res.status == "verified"
        and (res.approved_by or "").strip()
        and (res.verification_evidence or "").strip()
    )


def incident_label(res: Optional[Resolution]) -> str:
    return VERIFIED if resolution_is_verified(res) else ENGINEER


def recompute_incident_status(session: Session, incident: Incident) -> None:
    res = session.exec(select(Resolution).where(Resolution.incident_id == incident.id)).first()
    if resolution_is_verified(res):
        incident.verification_status = "verified"
    else:
        has_steps = session.exec(select(InvestigationStep).where(InvestigationStep.incident_id == incident.id)).first()
        has_fb = session.exec(select(Feedback).where(Feedback.incident_id == incident.id)).first()
        incident.verification_status = "engineer_reported" if (res or has_steps or has_fb) else "unverified"
    incident.resolution_status = "resolved" if res else "open"
    session.add(incident)


def key_label(key: str, labels: dict[str, str]) -> str:
    return labels.get(key, ENGINEER)


def filter_cites(cites: list[str], allowed: dict[str, str]) -> tuple[list[str], int]:
    """Keep only allowed citation keys (exact match, case-insensitive). Returns (kept, removed_count)."""
    lookup = {k.upper(): k for k in allowed}
    kept: list[str] = []
    removed = 0
    for c in cites or []:
        k = lookup.get(str(c).strip().upper())
        if k and k not in kept:
            kept.append(k)
        elif not k:
            removed += 1
    return kept, removed
