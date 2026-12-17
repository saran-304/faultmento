"""Idempotent loader for the 12 SYNTHETIC demo incidents.

- SQLite: insert by code, skip if the code already exists. Never deletes anything.
- Hindsight: retain every event with deterministic document IDs; events whose memory_sync row
  is already 'retained' are skipped, so a second run re-retains nothing.

CLI:  python -m seed.load_seed      (run from backend/)
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from sqlmodel import Session, select

from app.models import Incident, InvestigationStep, Resolution
from app.services import log_parser
from app.services.evidence_service import recompute_incident_status
from app.services.memory_sync import sync_event

SEED_FILE = Path(__file__).with_name("synthetic_incidents.json")


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load_seed(session: Session, hindsight) -> dict:
    t0 = time.monotonic()
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))["incidents"]
    out = {"incidents_total": len(data), "created": 0, "skipped": 0,
           "events_retained": 0, "events_already_retained": 0, "events_failed": 0, "errors": []}
    for rec in data:
        inc = session.exec(select(Incident).where(Incident.code == rec["code"])).first()
        if inc is None:
            pf = log_parser.parse_log(rec["raw_log"], rec["mcu"])
            observed = _dt(rec["observed_at"])
            inc = Incident(
                code=rec["code"], title=rec["title"], mcu=rec["mcu"], board_rev=rec["board_rev"],
                fw_version=rec["fw_version"], conditions=rec["conditions"], observations=rec["observations"],
                raw_log=rec["raw_log"], parsed_fault=pf.model_dump_json(), parse_quality=pf.quality,
                pattern_tag=rec.get("pattern_tag"), production_lot=rec.get("production_lot"),
                synthetic=True, observed_at=observed, created_at=observed,
            )
            session.add(inc)
            session.commit()
            session.refresh(inc)
            for n, st in enumerate(rec["steps"], start=1):
                session.add(InvestigationStep(incident_id=inc.id, seq=n, created_at=observed, **st))
            if rec.get("resolution"):
                r = rec["resolution"]
                session.add(Resolution(incident_id=inc.id, approved_at=observed, **r))
            session.commit()
            recompute_incident_status(session, inc)
            session.commit()
            out["created"] += 1
        else:
            out["skipped"] += 1

        events = [("report", inc.id)]
        events += [("step", s.id) for s in session.exec(
            select(InvestigationStep).where(InvestigationStep.incident_id == inc.id).order_by(InvestigationStep.seq)).all()]
        res = session.exec(select(Resolution).where(Resolution.incident_id == inc.id)).first()
        if res:
            events.append(("resolution", res.id))
        for kind, sid in events:
            row, outcome = sync_event(session, hindsight, kind, sid)
            if outcome == "retained":
                out["events_retained"] += 1
            elif outcome == "skipped":
                out["events_already_retained"] += 1
            else:
                out["events_failed"] += 1
                if len(out["errors"]) < 3:
                    out["errors"].append(f"{row.document_id}: {row.last_error}")
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


if __name__ == "__main__":
    from app.database import get_engine, init_db
    from app.deps import get_hindsight

    init_db()
    with Session(get_engine()) as s:
        print(json.dumps(load_seed(s, get_hindsight()), indent=2))
