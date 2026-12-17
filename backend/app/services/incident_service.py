"""Incident lookup/creation helpers shared by routers and the investigation service."""
from __future__ import annotations

import json
import re
from typing import Optional

from sqlmodel import Session, func, select

from ..models import Incident
from ..schemas import IncidentCreate
from . import log_parser
from .memory_sync import sync_event


def get_incident(session: Session, ref: str | int) -> Optional[Incident]:
    ref_s = str(ref).strip()
    if ref_s.isdigit():
        return session.get(Incident, int(ref_s))
    return session.exec(select(Incident).where(Incident.code == ref_s.upper())).first()


def next_live_code(session: Session) -> str:
    codes = session.exec(select(Incident.code).where(Incident.synthetic == False)).all()  # noqa: E712
    nums = [int(m.group(1)) for c in codes if (m := re.fullmatch(r"INC-(\d{4,})", c))]
    return f"INC-{(max(nums) + 1) if nums else 1:04d}"


def create_incident(session: Session, hindsight, payload: IncidentCreate):
    pf = log_parser.parse_log(payload.raw_log, payload.mcu)
    inc = Incident(
        code=next_live_code(session),
        title=payload.title.strip(),
        mcu=payload.mcu,
        mcu_variant=payload.mcu_variant,
        board_rev=payload.board_rev.strip(),
        fw_version=payload.fw_version.strip(),
        conditions=payload.conditions,
        observations=payload.observations,
        raw_log=payload.raw_log,
        parsed_fault=pf.model_dump_json(),
        parse_quality=pf.quality,
        production_lot=payload.production_lot,
        synthetic=False,
    )
    session.add(inc)
    session.commit()
    session.refresh(inc)
    row, outcome = sync_event(session, hindsight, "report", inc.id)
    return inc, row


def synthetic_present(session: Session) -> bool:
    return (session.exec(select(func.count()).select_from(Incident).where(Incident.synthetic == True)).one() or 0) > 0  # noqa: E712


def parsed(inc: Incident) -> log_parser.ParsedFault:
    return log_parser.ParsedFault.model_validate(json.loads(inc.parsed_fault or "{}"))
