import { Brain, BrainCircuit } from 'lucide-react'

export function MemoryToggle({ value, onChange }: { value: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="toggle" role="radiogroup" aria-label="Memory">
      <button type="button" className={!value ? 'active off' : ''} onClick={() => onChange(false)} aria-pressed={!value}>
        <Brain size={15} /> Memory OFF
      </button>
      <button type="button" className={value ? 'active on' : ''} onClick={() => onChange(true)} aria-pressed={value}>
        <BrainCircuit size={15} /> Memory ON
      </button>
    </div>
  )
}
