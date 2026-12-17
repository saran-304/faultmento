import { Link } from 'react-router-dom'
import type { IncidentCard, RecalledMemory } from '../types'
import { StatusBadge } from './StatusBadge'

export function EvidenceCard({ card, memories }: { card: IncidentCard; memories: RecalledMemory[] }) {
  return (
    <div className="card evidence">
      <div className="card-head">
        <Link to={`/incidents/${card.code}`} className="code">{card.code}</Link>
        <StatusBadge label={card.label} />
        {card.synthetic && <span className="chip warn">synthetic</span>}
      </div>
      <div className="title">{card.title}</div>
      <div className="muted small">{card.mcu} · rev {card.board_rev} · fw {card.fw_version} · {card.resolution_status}</div>
      {card.why_similar && <div className="why"><span className="badge ai tiny">AI</span> {card.why_similar}</div>}
      {memories.length > 0 && (
        <details>
          <summary className="small">{memories.length} recalled memor{memories.length === 1 ? 'y' : 'ies'}</summary>
          <ul className="mem-list">
            {memories.map((m) => (
              <li key={m.memory_id}>
                <span className="mono tiny muted">{m.document_id ?? 'no document'} · {m.type}{m.cited ? ' · cited' : ''}</span>
                <div className="small">{m.text}</div>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Link to={`/incidents/${card.code}`} className="small">Open timeline →</Link>
    </div>
  )
}
