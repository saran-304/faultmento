import type { Label } from '../types'

const CLS: Record<Label, string> = { VERIFIED: 'badge verified', 'ENGINEER-REPORTED': 'badge engineer', 'AI HYPOTHESIS': 'badge ai' }

export function StatusBadge({ label }: { label: Label }) {
  return <span className={CLS[label]}>{label}</span>
}

export function SyncBadge({ status }: { status?: string | null }) {
  if (!status) return <span className="chip muted">not synced</span>
  const cls = status === 'retained' ? 'chip ok' : status === 'failed' ? 'chip err' : 'chip warn'
  return <span className={cls}>memory: {status}</span>
}
