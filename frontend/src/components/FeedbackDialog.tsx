import { useState } from 'react'
import { api, ApiError } from '../services/api'
import type { FeedbackResult } from '../types'

interface Props {
  suggestionId: number
  itemRef: string
  itemText: string
  verdict: 'confirmed' | 'corrected'
  onClose: () => void
  onDone: (r: FeedbackResult) => void
}

export function FeedbackDialog({ suggestionId, itemRef, itemText, verdict, onClose, onDone }: Props) {
  const [text, setText] = useState('')
  const [evidence, setEvidence] = useState('')
  const [role, setRole] = useState('Bench engineer')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const submit = async () => {
    if (verdict === 'corrected' && !text.trim()) { setErr('Please enter the actual finding.'); return }
    setBusy(true); setErr(null)
    try {
      const r = await api.post<FeedbackResult>(`/suggestions/${suggestionId}/feedback`, {
        item_ref: itemRef, verdict, engineer_text: text, evidence: evidence || null, author_role: role,
      })
      onDone(r)
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(false) }
  }
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>{verdict === 'corrected' ? 'Correct this finding' : 'Confirm this finding'}</h3>
        <p className="muted small">Finding: “{itemText}”</p>
        <label>{verdict === 'corrected' ? 'What is the actual finding? (required)' : 'Comment (optional)'}
          <textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
        </label>
        <label>Evidence (optional)<input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="e.g. scope capture, bench measurement" /></label>
        <label>Your role<input value={role} onChange={(e) => setRole(e.target.value)} /></label>
        <p className="muted small">Saved as ENGINEER-REPORTED. A confirmation does not make anything VERIFIED; use the resolve flow with evidence for that.</p>
        {err && <div className="alert err">{err}</div>}
        <div className="actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={busy} onClick={submit}>{busy ? 'Saving…' : 'Save feedback'}</button>
        </div>
      </div>
    </div>
  )
}
