import { useState } from 'react'
import { Loader2, Play } from 'lucide-react'
import { IncidentFormView } from '../components/IncidentFormView'
import { MemoryToggle } from '../components/MemoryToggle'
import { BriefView } from '../components/BriefView'
import { api, ApiError } from '../services/api'
import { EMPTY_FORM } from '../samples'
import type { IncidentForm, InvestigationResponse } from '../types'

export default function Investigate({ onDataChanged }: { onDataChanged: () => void }) {
  const [form, setForm] = useState<IncidentForm>({ ...EMPTY_FORM })
  const [memory, setMemory] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [result, setResult] = useState<InvestigationResponse | null>(null)
  // Re-use the saved incident while the form is unchanged, so OFF and ON analyse the same record.
  const [saved, setSaved] = useState<{ code: string; key: string } | null>(null)

  const analyse = async () => {
    if (!form.title.trim()) { setErr('Please enter an incident title.'); return }
    setBusy(true); setErr(null)
    const key = JSON.stringify(form)
    try {
      const body = saved && saved.key === key
        ? { incident_id: saved.code, memory, allow_fallback_off: false }
        : { incident: form, memory, allow_fallback_off: false }
      const r = await api.post<InvestigationResponse>('/investigate', body)
      setSaved({ code: r.incident_code, key })
      setResult(r)
      onDataChanged()
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.message}` : String(e))
      setResult(null)
      if (e instanceof ApiError && e.code === 'memory_unavailable') onDataChanged()
    } finally { setBusy(false) }
  }

  return (
    <div className="split">
      <div className="panel left">
        <h2>Report a failure</h2>
        <IncidentFormView form={form} onChange={setForm} />
        {saved && saved.key === JSON.stringify(form) && <p className="muted small">Analysing saved incident {saved.code} (edit the form to create a new incident).</p>}
        <div className="analyse-bar">
          <MemoryToggle value={memory} onChange={setMemory} />
          <button className="btn primary" onClick={analyse} disabled={busy}>
            {busy ? <Loader2 className="spin" size={16} /> : <Play size={16} />} Analyse
          </button>
        </div>
      </div>
      <div className="panel right">
        {err && <div className="alert err">{err}</div>}
        {busy && <div className="muted">Analysing{memory ? ' with memory' : ''}…</div>}
        {!result && !busy && !err && <div className="empty">Load a sample log or paste your own, choose Memory OFF or ON, then Analyse.</div>}
        {result && !busy && <BriefView key={result.suggestion_id} r={result} />}
      </div>
    </div>
  )
}
