import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../services/api'
import type { Incident } from '../types'
import { StatusBadge } from '../components/StatusBadge'

export default function Incidents() {
  const [rows, setRows] = useState<Incident[]>([])
  const [mcu, setMcu] = useState('')
  const [status, setStatus] = useState('')
  const [synthetic, setSynthetic] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const nav = useNavigate()

  useEffect(() => {
    const p = new URLSearchParams()
    if (mcu) p.set('mcu', mcu)
    if (status) p.set('status', status)
    if (synthetic) p.set('synthetic', synthetic)
    api.get<Incident[]>(`/incidents?${p}`).then(setRows).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)))
  }, [mcu, status, synthetic])

  return (
    <div className="panel">
      <h2>Incidents</h2>
      <div className="filters">
        <select value={mcu} onChange={(e) => setMcu(e.target.value)}><option value="">All MCUs</option><option>ESP32</option><option>STM32</option></select>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option><option value="verified">Verified</option><option value="engineer_reported">Engineer-reported</option>
          <option value="unverified">Unverified</option><option value="open">Open</option><option value="resolved">Resolved</option>
        </select>
        <select value={synthetic} onChange={(e) => setSynthetic(e.target.value)}><option value="">Synthetic + live</option><option value="true">Synthetic only</option><option value="false">Live only</option></select>
      </div>
      {err && <div className="alert err">{err}</div>}
      <table className="table">
        <thead><tr><th>ID</th><th>Title</th><th>MCU</th><th>Board rev</th><th>Verification</th><th>Date</th><th>Resolution</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} onClick={() => nav(`/incidents/${r.code}`)}>
              <td className="mono">{r.code}</td><td>{r.title}</td><td>{r.mcu}</td><td>{r.board_rev}</td>
              <td><StatusBadge label={r.label} /></td>
              <td className="small muted">{(r.observed_at ?? r.created_at).slice(0, 10)}</td><td>{r.resolution_status}</td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={7} className="muted">No incidents. Load synthetic history on the Memory page or report one on Investigate.</td></tr>}
        </tbody>
      </table>
    </div>
  )
}
