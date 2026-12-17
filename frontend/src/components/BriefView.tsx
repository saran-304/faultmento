import { useState, type ReactNode } from 'react'
import { AlertTriangle, Check, CheckCircle2, Cpu, Database, FlaskConical, ListChecks, Pencil, Search, ShieldCheck, XCircle } from 'lucide-react'
import type { FeedbackResult, Finding, InvestigationResponse, Label } from '../types'
import { StatusBadge } from './StatusBadge'
import { EvidenceCard } from './EvidenceCard'
import { FeedbackDialog } from './FeedbackDialog'

export function CountsBar({ r }: { r: InvestigationResponse }) {
  if (r.memory_status === 'unavailable')
    return <div className="alert err"><AlertTriangle size={15} /> {r.memory_notice ?? 'Memory unavailable — this investigation used no history'}{r.memory_error ? ` (${r.memory_error})` : ''}</div>
  if (r.memory_mode === 'off') return <div className="counts off">Memory OFF — 0 memories used · model {r.model}</div>
  return (
    <div className="counts on">
      Memories retrieved: <b>{r.memories_retrieved}</b> · included: <b>{r.memories_included}</b> · cited: <b>{r.memories_cited_valid}</b> · model {r.model}
    </div>
  )
}

function Section({ icon, title, children, count }: { icon: ReactNode; title: string; children: ReactNode; count?: number }) {
  return (
    <section className="section">
      <h3>{icon} {title} {count !== undefined && <span className="muted small">({count})</span>}</h3>
      {children}
    </section>
  )
}

interface FbState { [id: string]: FeedbackResult }

export function BriefView({ r, compact = false }: { r: InvestigationResponse; compact?: boolean }) {
  const [dialog, setDialog] = useState<null | { id: string; text: string; verdict: 'confirmed' | 'corrected' }>(null)
  const [fb, setFb] = useState<FbState>({})
  const pf = r.error_information.parsed

  const Actions = ({ id, text }: { id: string; text: string }) => {
    if (compact) return null
    const res = fb[id]
    if (res)
      return res.retention_status === 'retained'
        ? <span className="chip ok"><Check size={12} /> Saved to memory ({res.document_id})</span>
        : <span className="chip err">Saved locally; memory retention failed — retry from Memory page{res.error ? `: ${res.error}` : ''}</span>
    return (
      <span className="fb-actions">
        <button className="btn tiny ghost" onClick={() => setDialog({ id, text, verdict: 'confirmed' })}><CheckCircle2 size={12} /> Confirm</button>
        <button className="btn tiny ghost" onClick={() => setDialog({ id, text, verdict: 'corrected' })}><Pencil size={12} /> Correct</button>
      </span>
    )
  }

  const Cites = ({ f }: { f: Finding }) => (
    <>
      {f.cites.length > 0 && <div className="cites">cites: {f.cites.map((c) => <span key={c.key} className={`cite ${labelCls(c.label)}`}>{c.key}</span>)}</div>}
      {f.notes.map((n) => <div key={n} className="note">⚠ {n}</div>)}
    </>
  )

  const FindingRow = ({ f, prefix }: { f: Finding; prefix?: string }) => (
    <li className="finding">
      <div className="finding-main">
        <StatusBadge label={f.label} />
        <span>{prefix}{f.text}</span>
      </div>
      {f.detail && <div className="muted small detail">{f.detail}</div>}
      <Cites f={f} />
      <Actions id={f.id} text={f.text} />
    </li>
  )

  return (
    <div className="brief">
      <CountsBar r={r} />
      <Section icon={<Cpu size={16} />} title={`Failure summary · ${r.incident_code}`}>
        <ul className="findings"><FindingRow f={r.failure_summary} /></ul>
      </Section>

      <Section icon={<Search size={16} />} title="Error information">
        <div className="parsed">
          <span className="chip">parse: {pf.quality}</span>
          {pf.mcu_detected && <span className="chip">MCU: {pf.mcu_detected}</span>}
          {pf.fault_type && <span className="chip">fault: {pf.fault_type}</span>}
          {pf.cause && <span className="chip">cause: {pf.cause}</span>}
          {pf.core !== null && <span className="chip">core {pf.core}</span>}
          {pf.task && <span className="chip">task: {pf.task}</span>}
          {pf.reset_reason && <span className="chip">reset: {pf.reset_reason}</span>}
        </div>
        {Object.keys(pf.registers).length > 0 && !compact && (
          <div className="regs mono small">{Object.entries(pf.registers).map(([k, v]) => <span key={k}>{k}={v}</span>)}</div>
        )}
        {pf.backtrace.length > 0 && !compact && <div className="mono small muted">Backtrace: {pf.backtrace.map((b) => `${b.pc}:${b.sp}`).join(' ')}</div>}
        {pf.notes.map((n) => <div key={n} className="note">{n}</div>)}
        <ul className="findings">{r.error_information.log_findings.map((f) => <FindingRow key={f.id} f={f} />)}</ul>
      </Section>

      <Section icon={<Database size={16} />} title="Similar past incidents" count={r.similar_incidents.length}>
        {r.similar_incidents.length === 0
          ? <p className="muted small">{r.memory_mode === 'off' ? 'Memory OFF — no history used.' : 'No similar incidents found in memory.'}</p>
          : <div className="cards">{r.similar_incidents.map((c) => <EvidenceCard key={c.code} card={c} memories={r.supporting_evidence.filter((m) => m.incident_code === c.code)} />)}</div>}
      </Section>

      <Section icon={<ShieldCheck size={16} />} title="Confirmed root causes (from verified records)" count={r.confirmed_root_causes.length}>
        {r.confirmed_root_causes.length === 0 ? <p className="muted small">None. Only approved resolutions with evidence appear here; the AI cannot add to this list.</p> : (
          <ul className="findings">{r.confirmed_root_causes.map((c) => (
            <li key={c.id} className="finding">
              <div className="finding-main"><StatusBadge label={c.label} /><span><b>{c.incident_code}:</b> {c.root_cause}</span></div>
              <div className="small">Fix: {c.fix}</div>
              <div className="muted small">Evidence: {c.verification_evidence} · approved by {c.approved_by} · source {c.source_key}</div>
              <Actions id={c.id} text={`${c.incident_code} root cause: ${c.root_cause}`} />
            </li>))}
          </ul>)}
      </Section>

      <Section icon={<XCircle size={16} />} title="Previously ruled out" count={r.ruled_out_hypotheses.length}>
        {r.ruled_out_hypotheses.length === 0 ? <p className="muted small">No ruled-out hypotheses in retrieved history.</p> : (
          <ul className="findings">{r.ruled_out_hypotheses.map((ro) => (
            <li key={ro.id} className="finding">
              <div className="finding-main"><StatusBadge label={ro.label} /><span className="struck">{ro.statement}</span></div>
              <div className="muted small">{ro.source}</div>
              <Actions id={ro.id} text={`Previously ruled out: ${ro.statement}`} />
            </li>))}
          </ul>)}
      </Section>

      {r.engineer_feedback.length > 0 && (
        <Section icon={<Pencil size={16} />} title="Engineer corrections & confirmations from memory" count={r.engineer_feedback.length}>
          <ul className="findings">{r.engineer_feedback.map((n) => (
            <li key={n.source_key} className="finding">
              <div className="finding-main"><StatusBadge label={n.label} /><span>“{n.engineer_text}”</span></div>
              <div className="muted small">{n.verdict} · source {n.source_key}{n.item_text ? ` · on: “${n.item_text}”` : ''}</div>
            </li>))}
          </ul>
        </Section>
      )}

      <Section icon={<FlaskConical size={16} />} title="Hypotheses" count={r.hypotheses.length}>
        <ul className="findings">{r.hypotheses.map((f) => <FindingRow key={f.id} f={f} prefix={`${f.id}: `} />)}</ul>
      </Section>

      <Section icon={<ListChecks size={16} />} title="Debugging steps" count={r.debugging_steps.length}>
        <ol className="findings">{r.debugging_steps.map((f) => <FindingRow key={f.id} f={f} />)}</ol>
      </Section>

      <Section icon={<AlertTriangle size={16} />} title={`Confidence: ${r.confidence}`}>
        <p className="small"><span className="badge ai tiny">AI</span> {r.uncertainty}</p>
      </Section>

      {!compact && (
        <Section icon={<Database size={16} />} title="Supporting evidence (raw recalled memories)" count={r.supporting_evidence.length + r.memory_only_facts.length}>
          {r.supporting_evidence.length + r.memory_only_facts.length === 0 ? <p className="muted small">None.</p> : (
            <ul className="mem-list">
              {r.supporting_evidence.map((m) => (
                <li key={m.memory_id}><span className="mono tiny muted">{m.document_id} · {m.type} · {m.incident_code}{m.cited ? ' · CITED' : ''}</span><div className="small">{m.text}</div></li>
              ))}
              {r.memory_only_facts.map((m) => (
                <li key={m.memory_id} className="unmapped"><span className="mono tiny muted">{m.document_id ?? 'no document'} · {m.type} · {m.mapped ? 'this incident' : 'memory-only fact (not linked to a recorded incident)'}</span><div className="small">{m.text}</div></li>
              ))}
            </ul>)}
        </Section>
      )}

      {dialog && (
        <FeedbackDialog suggestionId={r.suggestion_id} itemRef={dialog.id} itemText={dialog.text} verdict={dialog.verdict}
          onClose={() => setDialog(null)} onDone={(res) => { setFb((s) => ({ ...s, [dialog.id]: res })); setDialog(null) }} />
      )}
    </div>
  )
}

export function labelCls(l: Label) {
  return l === 'VERIFIED' ? 'verified' : l === 'ENGINEER-REPORTED' ? 'engineer' : 'ai'
}
