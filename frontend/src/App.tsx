import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { Activity, Cpu } from 'lucide-react'
import { api } from './services/api'
import type { Health, Incident } from './types'
import { SyntheticBanner } from './components/SyntheticBanner'
import Investigate from './pages/Investigate'
import Incidents from './pages/Incidents'
import IncidentDetail from './pages/IncidentDetail'
import Memory from './pages/Memory'
import Compare from './pages/Compare'

function HealthPill({ h, down }: { h: Health | null; down: boolean }) {
  if (down) return <span className="pill err"><Activity size={13} /> Backend unreachable</span>
  if (!h) return <span className="pill">…</span>
  const map = { ok: ['ok', 'Connected'], unavailable: ['err', 'Unavailable'], not_configured: ['warn', 'Not configured'] } as const
  const [cls, text] = map[h.hindsight]
  return (
    <span className="pills">
      <span className={`pill ${cls}`} title={`bank ${h.bank_id}`}><Activity size={13} /> Hindsight: {text}</span>
      <span className={`pill ${h.groq === 'configured' ? 'ok' : 'warn'}`}>Groq: {h.groq === 'configured' ? 'configured' : 'not configured'}</span>
    </span>
  )
}

function Shell() {
  const [health, setHealth] = useState<Health | null>(null)
  const [down, setDown] = useState(false)
  const [synthetic, setSynthetic] = useState(false)
  const loc = useLocation()

  const refresh = useCallback(() => {
    api.get<Health>('/health').then((h) => { setHealth(h); setDown(false) }).catch(() => setDown(true))
    api.get<Incident[]>('/incidents?synthetic=true').then((r) => setSynthetic(r.length > 0)).catch(() => undefined)
  }, [])
  useEffect(() => { refresh() }, [refresh, loc.pathname])
  useEffect(() => { const t = setInterval(refresh, 15000); return () => clearInterval(t) }, [refresh])

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><Cpu size={20} /> FaultMemento <span className="tagline">Your team's hardware failure memory.</span></div>
        <nav>
          <NavLink to="/" end>Investigate</NavLink>
          <NavLink to="/incidents">Incidents</NavLink>
          <NavLink to="/memory">Memory</NavLink>
          <NavLink to="/compare">Compare</NavLink>
        </nav>
        <HealthPill h={health} down={down} />
      </header>
      {synthetic && <SyntheticBanner />}
      <main>
        <Routes>
          <Route path="/" element={<Investigate onDataChanged={refresh} />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/incidents/:code" element={<IncidentDetail />} />
          <Route path="/memory" element={<Memory onDataChanged={refresh} />} />
          <Route path="/compare" element={<Compare onDataChanged={refresh} />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  return <BrowserRouter><Shell /></BrowserRouter>
}
