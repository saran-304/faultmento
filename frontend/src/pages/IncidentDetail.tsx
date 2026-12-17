import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import { api, ApiError } from '../services/api'
import type { IncidentDetail as Detail, SyncInfo } from '../types'
import { StatusBadge, SyncBadge } from '../components/StatusBadge'

function Sync({ s, onRetry }: { s: SyncInfo | null; onRetry: () => void }) {
  return (
    <span className="sync">
      <SyncBadge status={s?.status} />
      {s && <span className="mono tiny muted">{s.document_id}</span>}
      {s?.status === 'failed' && <button className="btn tiny ghost" onClick={onRetry}><RefreshCw size={12} /> Retry</button>}
      {s?.last_error && s.status !== 'retained' && <span className="tiny err-text">{s.last_error}</span>}
    </span>
  )
}

export default function IncidentDetail() {
  const { code = '' } = useParams()
  const [d, setD] = useState<Detail | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [step, setStep] = useState({ action: '', result: '', hypothesis: '', hypothesis_outcome: '', author_role: 'Bench engineer' })
  const [res, setRes] = useState({ root_cause: '', fix: '', verification_evidence: '', approved_by: '', status: 'engineer_reported' })
  const [msg, setMsg] = useState<string | null>(null)

  const load = useCallback(() => {
    api.get<Detail>(`/incidents/${code}`).then(setD).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }, [code])
  useEffect(load, [load])

  const retry = async () => {
    const r = await api.post<{ attempted: number; retained: number; failed: number }>('/memory/sync/retry')
    setMsg(`Retry: ${r.retained} retained, ${r.failed} failed of ${r.attempted}.`)
    load()
  }
  const addStep = async () => {
    try {
      const r = await api.post<{ memory_sync: SyncInfo }>(`/incidents/${code}/steps`, { ...step, hypothesis: step.hypothesis || null, hypothesis_outcome: step.hypothesis_outcome || null })
      setMsg(r.memory_sync.status === 'retained' ? 'Step saved to memory.' : 'Step saved locally; memory retention failed — Retry.')
      setStep({ ...step, action: '', result: '', hypothesis: '', hypothesis_outcome: '' }); load()
    } catch (e) { setMsg(e instanceof ApiError ? e.message : String(e)) }
  }
  const resolve = async () => {
    try {
      const r = await api.post<{ memory_sync: SyncInfo }>(`/incidents/${code}/resolve`, { ...res, approved_by: res.approved_by || null })
      setMsg(r.memory_sync.status === 'retained' ? 'Resolution saved to memory.' : 'Resolution saved locally; memory retention failed — Retry.')
      load()
    } catch (e) { setMsg(e instanceof ApiError ? e.message : String(e)) }
  }

  if (err) return <div className="panel"><div className="alert err">{err}</div></div>
  if (!d) return <div className="panel muted">Loading…</div>
  const i = d.incident
  return (
    <div className="panel">
      <Link to="/incidents" className="small">← Incidents</Link>
      <h2><span className="mono">{i.code}</span> {i.title} <StatusBadge label={i.label} /> {i.synthetic && <span className="chip warn">synthetic</span>}</h2>
      <div className="muted small">{i.mcu} · rev {i.board_rev} · fw {i.fw_version}{i.production_lot ? ` · lot ${i.production_lot}` : ''} · {i.resolution_status} · parse {i.parse_quality}</div>
      {msg && <div className="alert info">{msg}</div>}
      <ol className="timeline">
        <li><div className="tl-head"><b>Report</b><Sync s={d.report_sync} onRetry={retry} /></div>
          <div className="small">Conditions: {i.conditions || '—'}</div>
          <div className="small">Observations: {i.observations || '—'}</div>
          <pre className="mono log small">{i.raw_log}</pre></li>
        {d.steps.map((s) => (
          <li key={s.id}><div className="tl-head"><b>Step {s.seq}</b> <span className="muted small">{s.author_role}</span><StatusBadge label="ENGINEER-REPORTED" /><Sync s={s.sync} onRetry={retry} /></div>
            <div className="small">Action: {s.action}</div><div className="small">Result: {s.result}</div>
            {s.hypothesis && <div className={`small ${s.hypothesis_outcome === 'ruled_out' ? 'struck' : ''}`}>Hypothesis: {s.hypothesis} — <b>{s.hypothesis_outcome?.replace('_', ' ') ?? 'n/a'}</b></div>}</li>
        ))}
        {d.resolution && (
          <li><div className="tl-head"><b>Resolution</b><StatusBadge label={d.resolution.verified ? 'VERIFIED' : 'ENGINEER-REPORTED'} /><Sync s={d.resolution.sync} onRetry={retry} /></div>
            <div className="small">Root cause: {d.resolution.root_cause}</div><div className="small">Fix: {d.resolution.fix}</div>
            <div className="small muted">Evidence: {d.resolution.verification_evidence || '—'} · approved by {d.resolution.approved_by ?? '—'}</div></li>
        )}
        {d.feedback.map((f) => (
          <li key={f.id}><div className="tl-head"><b>Feedback {f.verdict}</b> <span className="muted small">{f.author_role}</span><StatusBadge label="ENGINEER-REPORTED" /><Sync s={f.sync} onRetry={retry} /></div>
            <div className="small muted">On: “{f.item_text}”</div><div className="small">“{f.engineer_text}”</div></li>
        ))}
      </ol>
      {d.suggestions.length > 0 && (
        <div className="small muted">AI runs: {d.suggestions.map((s) => `#${s.id} memory ${s.memory_mode} (${s.memories_retrieved}/${s.memories_included}/${s.memories_cited_valid})`).join(' · ')}</div>
      )}
      <div className="grid2">
        <div className="card">
          <h3>Add investigation step</h3>
          <label>Action<input value={step.action} onChange={(e) => setStep({ ...step, action: e.target.value })} /></label>
          <label>Result<input value={step.result} onChange={(e) => setStep({ ...step, result: e.target.value })} /></label>
          <label>Hypothesis tested<input value={step.hypothesis} onChange={(e) => setStep({ ...step, hypothesis: e.target.value })} /></label>
          <label>Outcome<select value={step.hypothesis_outcome} onChange={(e) => setStep({ ...step, hypothesis_outcome: e.target.value })}>
            <option value="">—</option><option value="ruled_out">ruled out</option><option value="supported">supported</option><option value="inconclusive">inconclusive</option></select></label>
          <label>Your role<input value={step.author_role} onChange={(e) => setStep({ ...step, author_role: e.target.value })} /></label>
          <button className="btn" disabled={!step.action.trim()} onClick={addStep}>Add step</button>
        </div>
        {!d.resolution && (
          <div className="card">
            <h3>Resolve</h3>
            <label>Root cause<input value={res.root_cause} onChange={(e) => setRes({ ...res, root_cause: e.target.value })} /></label>
            <label>Fix<input value={res.fix} onChange={(e) => setRes({ ...res, fix: e.target.value })} /></label>
            <label>Verification evidence<input value={res.verification_evidence} onChange={(e) => setRes({ ...res, verification_evidence: e.target.value })} /></label>
            <label>Approved by<input value={res.approved_by} onChange={(e) => setRes({ ...res, approved_by: e.target.value })} /></label>
            <label>Status<select value={res.status} onChange={(e) => setRes({ ...res, status: e.target.value })}>
              <option value="engineer_reported">engineer-reported</option><option value="verified">verified (needs evidence + approver)</option></select></label>
            <button className="btn" disabled={!res.root_cause.trim() || !res.fix.trim()} onClick={resolve}>Save resolution</button>
          </div>
        )}
      </div>
    </div>
  )
}
