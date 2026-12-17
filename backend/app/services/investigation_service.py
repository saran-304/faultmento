"""Investigation pipeline: parse -> (recall) -> one prompt template -> Groq -> evidence enforcement."""
from __future__ import annotations

import json
import re
from typing import Optional

from sqlmodel import Session, select

from ..models import Feedback, Incident, InvestigationStep, Resolution, Suggestion
from ..schemas import (
    EngineerNote,
    ErrorInformation,
    EvidenceRef,
    Finding,
    IncidentCard,
    InvestigationResponse,
    LLMBrief,
    RecalledMemory,
    RootCause,
    RuledOut,
)
from . import log_parser
from .evidence_service import AI, ENGINEER, VERIFIED, filter_cites, incident_label, resolution_is_verified
from .hindsight_service import HindsightError
from .incident_service import parsed, synthetic_present
from .memory_sync import feedback_doc, report_doc, resolution_doc, step_doc

PROMPT_VERSION = "v1"
TEMPERATURE = 0.2
MAX_INCIDENTS_IN_PROMPT = 5  # recall results are relevance-ordered; first 5 incidents win
UNAVAILABLE_NOTICE = "Memory unavailable — this investigation used no history"

SYSTEM_PROMPT = """You assist embedded hardware engineers investigating device failures (ESP32, STM32).
Rules:
- You may cite ONLY citation keys listed in HISTORICAL MEMORY (the text inside square brackets, e.g. INC-S001 or INC-S001-step-02). If none apply, or HISTORICAL MEMORY says none provided, cite nothing (use empty lists).
- Never invent past incidents. similar_incidents may only use incident codes listed in HISTORICAL MEMORY.
- Never state that a root cause is verified. You do not set verification status.
- Distinguish what the log shows (log_findings) from what you infer (hypotheses). State uncertainty.
- Prefer debugging steps that discriminate between hypotheses. Mention previously ruled-out hypotheses (ruled_out_previously, with citations) so engineers avoid repeating them.
- Engineer corrections in HISTORICAL MEMORY are important context; take them into account and cite them.
- Output a single JSON object only, matching the schema exactly. No markdown."""

SCHEMA_TEXT = """{
  "failure_summary": "string",
  "log_findings": ["string"],
  "similar_incidents": [{"incident_code": "string", "why_similar": "string"}],
  "hypotheses": [{"id": "H1", "statement": "string", "reasoning": "string", "cites": ["citation key"]}],
  "ruled_out_previously": [{"statement": "string", "cites": ["citation key"]}],
  "debugging_steps": [{"order": 1, "action": "string", "expected_signal": "string", "cites": ["citation key"]}],
  "confidence": "low | medium | high",
  "uncertainty": "string"
}"""


class MemoryUnavailableError(Exception):
    pass


def build_query(inc: Incident, pf: log_parser.ParsedFault) -> str:
    parts = [inc.mcu]
    if pf.fault_type:
        parts.append(log_parser.FAULT_LABELS.get(pf.fault_type, pf.fault_type))
    if pf.cause:
        parts.append(pf.cause)
    parts.append(inc.title)
    if inc.conditions:
        parts.append(inc.conditions[:200])
    if inc.board_rev:
        parts.append(f"board rev {inc.board_rev}")
    if inc.fw_version:
        parts.append(f"firmware {inc.fw_version}")
    return re.sub(r"\s+", " ", ", ".join(parts))[:600]


def _code_of(result: dict) -> Optional[str]:
    code = (result.get("metadata") or {}).get("incident_code")
    if code:
        return code.upper()
    doc = result.get("document_id") or ""
    m = re.match(r"^(INC-[A-Z0-9]+)-", doc, re.IGNORECASE)
    return m.group(1).upper() if m else None


class _History:
    """SQLite-backed history for the incidents a recall mapped to."""

    def __init__(self):
        self.incidents: list[Incident] = []
        self.steps: dict[int, list[InvestigationStep]] = {}
        self.resolutions: dict[int, Optional[Resolution]] = {}
        self.feedback: dict[int, list[Feedback]] = {}
        self.allowed: dict[str, str] = {}  # citation key -> label

    def load(self, session: Session, inc: Incident) -> None:
        self.incidents.append(inc)
        self.steps[inc.id] = session.exec(
            select(InvestigationStep).where(InvestigationStep.incident_id == inc.id).order_by(InvestigationStep.seq)
        ).all()
        res = session.exec(select(Resolution).where(Resolution.incident_id == inc.id)).first()
        self.resolutions[inc.id] = res
        self.feedback[inc.id] = session.exec(
            select(Feedback).where(Feedback.incident_id == inc.id).order_by(Feedback.seq)
        ).all()
        self.allowed[inc.code] = incident_label(res)
        self.allowed[report_doc(inc.code)] = ENGINEER
        for st in self.steps[inc.id]:
            self.allowed[step_doc(inc.code, st.seq)] = ENGINEER
        if res:
            self.allowed[resolution_doc(inc.code)] = VERIFIED if resolution_is_verified(res) else ENGINEER
        for fb in self.feedback[inc.id]:
            self.allowed[feedback_doc(inc.code, fb.seq)] = ENGINEER

    def block(self, recalled: list[dict]) -> str:
        lines: list[str] = []
        for inc in self.incidents:
            res = self.resolutions[inc.id]
            pf = parsed(inc)
            lines.append(
                f"[{inc.code}] status={incident_label(res)}{' SYNTHETIC' if inc.synthetic else ''} | "
                f"{inc.mcu} rev {inc.board_rev} fw {inc.fw_version} | {inc.title}"
            )
            lines.append(
                f"  [{report_doc(inc.code)}] Report: conditions: {inc.conditions or '-'}; "
                f"log: {log_parser.summarize(pf)} observations: {inc.observations or '-'}"
            )
            for st in self.steps[inc.id]:
                s = f"  [{step_doc(inc.code, st.seq)}] (ENGINEER-REPORTED) Step {st.seq}: {st.action} -> {st.result}"
                if st.hypothesis:
                    s += f" | hypothesis: {st.hypothesis} | outcome: {(st.hypothesis_outcome or 'n/a').upper()}"
                lines.append(s)
            if res:
                lab = VERIFIED if resolution_is_verified(res) else ENGINEER
                lines.append(
                    f"  [{resolution_doc(inc.code)}] ({lab}) Root cause: {res.root_cause} | Fix: {res.fix}"
                    + (f" | Evidence: {res.verification_evidence}" if res.verification_evidence else "")
                )
            for fb in self.feedback[inc.id]:
                lines.append(
                    f"  [{feedback_doc(inc.code, fb.seq)}] (ENGINEER-REPORTED {fb.verdict.upper()}) "
                    f"on suggestion '{fb.item_text[:200]}': \"{fb.engineer_text}\""
                )
        if recalled:
            lines.append("Recalled memory texts (from the memory service):")
            for r in recalled:
                lines.append(f"  - ({r.get('document_id') or 'no document'}) {r['text'][:400]}")
        return "\n".join(lines)


def _user_prompt(inc: Incident, pf: log_parser.ParsedFault, history_block: str) -> str:
    return f"""CURRENT INCIDENT {inc.code}
MCU: {inc.mcu} | board rev: {inc.board_rev or 'unknown'} | firmware: {inc.fw_version or 'unknown'}
Title: {inc.title}
Conditions: {inc.conditions or 'not stated'}
Observations: {inc.observations or 'none'}

PARSED LOG (from a deterministic parser; only fields present in the log):
{pf.model_dump_json()}

RAW LOG (may be truncated):
{(inc.raw_log or '')[:4000]}

HISTORICAL MEMORY:
{history_block}

Return JSON matching this schema:
{SCHEMA_TEXT}"""


def _finding(fid: str, text: str, cites: list[str], allowed: dict[str, str], detail: str = "") -> Finding:
    kept, removed = filter_cites(cites, allowed)
    notes = []
    if removed:
        notes.append(f"unsupported citation removed ({removed})")
    return Finding(
        id=fid,
        text=text,
        detail=detail,
        label=AI,
        cites=[EvidenceRef(key=k, label=allowed[k]) for k in kept],
        notes=notes,
    )


def investigate(
    session: Session,
    hindsight,
    llm,
    inc: Incident,
    *,
    memory: bool,
    allow_fallback_off: bool = False,
) -> InvestigationResponse:
    pf = parsed(inc)
    memory_status = "not_requested"
    memory_error: Optional[str] = None
    notice: Optional[str] = None
    results: list[dict] = []
    hist = _History()
    included: list[dict] = []
    self_or_unmapped: list[tuple[dict, Optional[str], bool]] = []

    if memory:
        try:
            if hindsight is None or not hindsight.configured:
                raise HindsightError("Hindsight is not configured.")
            results = hindsight.recall(build_query(inc, pf), max_tokens=2048, budget="mid", mcu=inc.mcu)
            memory_status = "ok"
        except HindsightError as e:
            if not allow_fallback_off:
                raise MemoryUnavailableError(str(e)) from None
            memory_status = "unavailable"
            memory_error = str(e)
            notice = UNAVAILABLE_NOTICE
            results = []

    # Map recall results -> SQLite incidents (authoritative). Unmapped never become incidents.
    loaded: dict[str, Incident] = {}
    for r in results:
        code = _code_of(r)
        meta_mcu = (r.get("metadata") or {}).get("mcu")
        target = None
        if code and code != inc.code and (not meta_mcu or meta_mcu.upper() == inc.mcu.upper()):
            target = loaded.get(code)
            if target is None and len(loaded) < MAX_INCIDENTS_IN_PROMPT:
                target = session.exec(select(Incident).where(Incident.code == code)).first()
                if target is not None:
                    loaded[code] = target
                    hist.load(session, target)
        if target is not None:
            included.append({**r, "_code": code})
        else:
            self_or_unmapped.append((r, code, code == inc.code))

    if memory_status == "ok":
        history_block = hist.block(included) if hist.incidents else "none relevant found in memory."
    else:
        history_block = "none provided (memory OFF)."

    brief, model_used = llm.generate(SYSTEM_PROMPT, _user_prompt(inc, pf, history_block), LLMBrief, TEMPERATURE)
    allowed = hist.allowed

    # ------------------------------------------------------ evidence enforcement
    summary = Finding(id="summary", text=brief.failure_summary, label=AI)
    log_findings = [_finding(f"finding-{i+1}", t, [], allowed) for i, t in enumerate(brief.log_findings)]

    by_code = {i.code: i for i in hist.incidents}
    cards: list[IncidentCard] = []
    seen: set[str] = set()

    def card(i: Incident, why: str) -> IncidentCard:
        return IncidentCard(
            code=i.code, title=i.title, mcu=i.mcu, board_rev=i.board_rev, fw_version=i.fw_version,
            label=incident_label(hist.resolutions[i.id]), synthetic=i.synthetic, why_similar=why,
            resolution_status=i.resolution_status,
        )

    for s in brief.similar_incidents:
        code = s.incident_code.strip().upper()
        if code in by_code and code not in seen:
            cards.append(card(by_code[code], s.why_similar))
            seen.add(code)
    for i in hist.incidents:
        if i.code not in seen:
            cards.append(card(i, "Retrieved from memory; not discussed by the model."))
            seen.add(i.code)

    root_causes = []
    for i in hist.incidents:
        res = hist.resolutions[i.id]
        if resolution_is_verified(res):
            root_causes.append(
                RootCause(
                    id=f"cause-{i.code}", incident_code=i.code, root_cause=res.root_cause, fix=res.fix,
                    verification_evidence=res.verification_evidence, approved_by=res.approved_by,
                    label=VERIFIED, source_key=resolution_doc(i.code),
                )
            )

    ruled_out: list[RuledOut] = []
    for i in hist.incidents:
        for st in hist.steps[i.id]:
            if st.hypothesis_outcome == "ruled_out":
                ruled_out.append(
                    RuledOut(
                        id=f"ruledout-{step_doc(i.code, st.seq)}", statement=st.hypothesis or st.action,
                        label=ENGINEER, source=f"ruled out in {i.code} step {st.seq}",
                        source_key=step_doc(i.code, st.seq),
                    )
                )
    for n, ro in enumerate(brief.ruled_out_previously):
        kept, _ = filter_cites(ro.cites, allowed)
        if kept:  # a "previously ruled out" claim without valid history is dropped
            ruled_out.append(
                RuledOut(id=f"ruledout-llm-{n+1}", statement=ro.statement, label=AI,
                         source="model summary citing " + ", ".join(kept), source_key=kept[0], from_llm=True)
            )

    hyps = [
        _finding(f"H{n+1}", h.statement, h.cites, allowed, detail=h.reasoning)
        for n, h in enumerate(brief.hypotheses)
    ]
    steps = [
        _finding(f"step-{n+1}", s.action, s.cites, allowed, detail=s.expected_signal)
        for n, s in enumerate(sorted(brief.debugging_steps, key=lambda x: x.order or 0))
    ]

    notes: list[EngineerNote] = []
    for i in hist.incidents:
        for fb in hist.feedback[i.id]:
            notes.append(
                EngineerNote(incident_code=i.code, source_key=feedback_doc(i.code, fb.seq), verdict=fb.verdict,
                             engineer_text=fb.engineer_text, item_text=fb.item_text, label=ENGINEER)
            )

    cited_keys = {c.key for f in hyps + steps + log_findings for c in f.cites}
    cited_keys |= {r.source_key for r in ruled_out if r.from_llm and r.source_key}
    cited_keys |= {c.code for c in cards if any(s.incident_code.strip().upper() == c.code for s in brief.similar_incidents)}

    evidence: list[RecalledMemory] = []
    for r in included:
        doc, code = r.get("document_id"), r["_code"]
        evidence.append(
            RecalledMemory(memory_id=r["id"], text=r["text"], type=r.get("type"), document_id=doc, incident_code=code,
                           mapped=True, included=True, cited=bool((doc and doc in cited_keys) or code in cited_keys))
        )
    memory_only = [
        RecalledMemory(memory_id=r["id"], text=r["text"], type=r.get("type"), document_id=r.get("document_id"),
                       incident_code=code if is_self else None, mapped=is_self, included=False, cited=False)
        for r, code, is_self in self_or_unmapped
    ]

    resp_counts = dict(
        memories_retrieved=len(results),
        memories_included=len(included),
        memories_cited_valid=sum(1 for e in evidence if e.cited),
    )

    sug = Suggestion(
        incident_id=inc.id, memory_mode="on" if memory else "off", model=model_used, temperature=TEMPERATURE,
        prompt_version=PROMPT_VERSION, memory_status=memory_status, memory_error=memory_error,
        retrieved_refs=json.dumps([
            {"document_id": r.get("document_id"), "incident_code": _code_of(r), "memory_id": r.get("id"), "type": r.get("type")}
            for r in results
        ]),
        **resp_counts,
    )
    session.add(sug)
    session.commit()
    session.refresh(sug)

    targets = (
        ["summary"] + [f.id for f in log_findings] + [h.id for h in hyps] + [s.id for s in steps]
        + [rc.id for rc in root_causes] + [r.id for r in ruled_out]
    )
    response = InvestigationResponse(
        suggestion_id=sug.id, incident_id=inc.id, incident_code=inc.code,
        memory_mode="on" if memory else "off", memory_status=memory_status, memory_error=memory_error,
        memory_notice=notice, model=model_used, synthetic_data_present=synthetic_present(session),
        failure_summary=summary,
        error_information=ErrorInformation(parsed=pf, log_findings=log_findings),
        similar_incidents=cards, confirmed_root_causes=root_causes, ruled_out_hypotheses=ruled_out,
        hypotheses=hyps, debugging_steps=steps, engineer_feedback=notes,
        confidence=brief.confidence, uncertainty=brief.uncertainty,
        supporting_evidence=evidence, memory_only_facts=memory_only, feedback_targets=targets,
        **resp_counts,
    )
    sug.brief_json = json.dumps({"llm": brief.model_dump(), "response": response.model_dump()})
    session.add(sug)
    session.commit()
    return response


def item_text_for(suggestion: Suggestion, item_ref: str) -> Optional[str]:
    """Look up the text of a finding in a stored suggestion (for feedback snapshots)."""
    try:
        resp = json.loads(suggestion.brief_json)["response"]
    except (KeyError, ValueError):
        return None
    if item_ref == "summary":
        return resp["failure_summary"]["text"]
    for f in resp["error_information"]["log_findings"] + resp["hypotheses"] + resp["debugging_steps"]:
        if f["id"] == item_ref:
            return f["text"]
    for rc in resp["confirmed_root_causes"]:
        if rc["id"] == item_ref:
            return f"{rc['incident_code']} root cause: {rc['root_cause']}"
    for ro in resp["ruled_out_hypotheses"]:
        if ro["id"] == item_ref:
            return f"Previously ruled out: {ro['statement']}"
    return None
