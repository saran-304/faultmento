import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Database, Loader2, MessageSquare, RefreshCw, Search } from 'lucide-react'
import { api, ApiError } from '../services/api'

interface SyncRow { id: number; document_id: string; event_kind: string; status: string; attempts: number; last_error: string | null; retained_at: string | null }
interface Status {
  configured: boolean; connection: string; api_version: string | null; bank_id: string; bank_exists: boolean | null
  hindsight_fact_count: number | null; error: string | null
  events_retained_by_faultmemento: { retained: number; failed: number; pending: number }
  recent_events: SyncRow[]; unretained_events: SyncRow[]
}
interface MappedResult { id: string; text: string; type: string | null; document_id: string | null; incident: null | { code: string; title: string; synthetic: boolean; verification_status: string } }
interface SeedResult { incidents_total: number; created: number; skipped: number; events_retained: number; events_already_retained: number; events_failed: number; errors: string[]; seconds: number }

function Results({ items }: { items: MappedResult[] }) {
  return (
    <ul className="mem-list">
      {items.map((m, i) => (
        <li key={m.id + i}>
          <span className="mono tiny muted">{m.document_id ?? 'no document'} · {m.type} · </span>
          {m.incident ? <Link className="tiny" to={`/incidents/${m.incident.code}`}>{m.incident.code} ({m.incident.verification_status}{m.incident.synthetic ? ', synthetic' : ''})</Link>
            : <span className="tiny muted">memory-only fact (no recorded incident)</span>}
          <div className="small">{m.text}</div>
        </li>
      ))}
    </ul>
  )
}

export default function Memory({ onDataChanged }: { onDataChanged: () => void }) {
  const [st, setSt] = useState<Status | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [seeding, setSeeding] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [seed, setSeed] = useState<SeedResult | null>(null)
  const [q, setQ] = useState('ESP32 brownout during Wi-Fi connect')
  const [recall, setRecall] = useState<{ count: number; results: MappedResult[] } | null>(null)
  const [ask, setAsk] = useState('What caused brownouts during Wi-Fi on ESP32 boards, and what was ruled out?')
  const [reflect, setReflect] = useState<{ text: string; based_on: MappedResult[] } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [retryMsg, setRetryMsg] = useState<string | null>(null)

  const load = useCallback(() => {
    api.get<Status>('/memory/status').then(setSt).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }, [])
  useEffect(load, [load])

  const runSeed = async () => {
    setSeeding(true); setSeed(null); setErr(null); setElapsed(0)
    const t0 = Date.now()
    const timer = setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 500)
    try {
      setSeed(await api.post<SeedResult>('/memory/seed'))
      onDataChanged()
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)) }
    finally { clearInterval(timer); setSeeding(false); load() }
  }
  const doRecall = async () => {
    setBusy('recall'); setErr(null)
    try { setRecall(await api.get(`/memory/recall?q=${encodeURIComponent(q)}`)) } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)) } finally { setBusy(null) }
  }
  const doReflect = async () => {
    setBusy('reflect'); setErr(null)
    try { setReflect(await api.post('/memory/reflect', { query: ask })) } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)) } finally { setBusy(null) }
  }
  const retry = async () => {
    const r = await api.post<{ attempted: number; retained: number; failed: number }>('/memory/sync/retry')
    setRetryMsg(`Retried ${r.attempted}: ${r.retained} retained, ${r.failed} failed.`); load()
  }

  const c = st?.events_retained_by_faultmemento
  return (
    <div className="panel">
      <h2><Database size={18} /> Memory</h2>
      {err && <div className="alert err">{err}</div>}
      {st && (
        <div className="grid2">
          <div className="card">
            <h3>Hindsight connection</h3>
            <div>Status: <b className={st.connection === 'ok' ? 'ok-text' : 'err-text'}>{st.connection}</b>{st.api_version && <span className="muted small"> · API {st.api_version}</span>}</div>
            <div>Bank: <span className="mono">{st.bank_id}</span> · exists: {st.bank_exists === null ? 'unknown' : st.bank_exists ? 'yes' : 'no'}</div>
            {st.hindsight_fact_count !== null && <div className="small">Facts reported by Hindsight for this bank: {st.hindsight_fact_count}</div>}
            {st.error && <div className="small err-text">{st.error}</div>}
          </div>
          <div className="card">
            <h3>Events retained by FaultMemento</h3>
            <div className="stats">
              <div><b>{c?.retained}</b><span>retained</span></div>
              <div><b>{c?.failed}</b><span>failed</span></div>
              <div><b>{c?.pending}</b><span>pending</span></div>
            </div>
            <div className="small muted">Counted from FaultMemento's own sync log (one row per retain attempt).</div>
            {(c?.failed ?? 0) + (c?.pending ?? 0) > 0 && <button className="btn tiny" onClick={retry}><RefreshCw size={12} /> Retry failed</button>}
            {retryMsg && <div className="small">{retryMsg}</div>}
          </div>
        </div>
      )}

      <div className="card">
        <h3>Load synthetic history</h3>
        <p className="small muted">Seeds 12 SYNTHETIC incidents into SQLite and retains each event (report, steps, resolution) as its own Hindsight document. Safe to run twice: nothing is duplicated.</p>
        <button className="btn primary" disabled={seeding} onClick={runSeed}>{seeding ? <><Loader2 className="spin" size={14} /> Seeding… {elapsed}s</> : 'Load synthetic history'}</button>
        {seed && (
          <div className="small seed-result">
            Incidents: {seed.created} created, {seed.skipped} already present (of {seed.incidents_total}). Memory events: {seed.events_retained} retained now,
            {' '}{seed.events_already_retained} already retained, <span className={seed.events_failed ? 'err-text' : ''}>{seed.events_failed} failed</span>. Took {seed.seconds}s.
            {seed.errors.map((e) => <div key={e} className="err-text tiny">{e}</div>)}
          </div>
        )}
      </div>

      <div className="grid2">
        <div className="card">
          <h3><Search size={15} /> Recall (raw)</h3>
          <div className="inline"><input value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn" disabled={busy === 'recall'} onClick={doRecall}>Recall</button></div>
          {recall && <><div className="small muted">{recall.count} results</div><Results items={recall.results} /></>}
        </div>
        <div className="card">
          <h3><MessageSquare size={15} /> Ask the memory (reflect)</h3>
          <div className="inline"><input value={ask} onChange={(e) => setAsk(e.target.value)} /><button className="btn" disabled={busy === 'reflect'} onClick={doReflect}>Ask</button></div>
          {reflect && <><p className="small"><span className="badge ai tiny">AI</span> {reflect.text}</p><div className="small muted">Based on {reflect.based_on.length} memories:</div><Results items={reflect.based_on} /></>}
        </div>
      </div>

      {st && (
        <div className="card">
          <h3>Latest retained events</h3>
          <table className="table small">
            <thead><tr><th>Document</th><th>Kind</th><th>Attempts</th><th>Retained at</th></tr></thead>
            <tbody>{st.recent_events.map((r) => <tr key={r.id}><td className="mono">{r.document_id}</td><td>{r.event_kind}</td><td>{r.attempts}</td><td>{r.retained_at}</td></tr>)}
              {st.recent_events.length === 0 && <tr><td colSpan={4} className="muted">None yet.</td></tr>}</tbody>
          </table>
          {st.unretained_events.length > 0 && <>
            <h3>Not yet retained</h3>
            <table className="table small"><tbody>{st.unretained_events.map((r) => <tr key={r.id}><td className="mono">{r.document_id}</td><td>{r.status}</td><td className="err-text">{r.last_error}</td></tr>)}</tbody></table>
          </>}
        </div>
      )}
    </div>
  )
}
