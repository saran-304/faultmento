import { FileText } from 'lucide-react'
import type { IncidentForm } from '../types'
import { SAMPLES } from '../samples'

export function IncidentFormView({ form, onChange }: { form: IncidentForm; onChange: (f: IncidentForm) => void }) {
  const set = <K extends keyof IncidentForm>(k: K, v: IncidentForm[K]) => onChange({ ...form, [k]: v })
  return (
    <div className="form">
      <div className="samples">
        <span className="muted small">Sample logs (synthetic):</span>
        {SAMPLES.map((s) => (
          <button key={s.name} type="button" className="btn ghost small" onClick={() => onChange({ ...s.form })}>
            <FileText size={13} /> {s.name}
          </button>
        ))}
      </div>
      <label>Incident title<input value={form.title} onChange={(e) => set('title', e.target.value)} placeholder="e.g. Brownout during Wi-Fi connect" /></label>
      <div className="row3">
        <label>MCU
          <select value={form.mcu} onChange={(e) => set('mcu', e.target.value as IncidentForm['mcu'])}>
            <option>ESP32</option><option>STM32</option>
          </select>
        </label>
        <label>Board revision<input value={form.board_rev} onChange={(e) => set('board_rev', e.target.value)} placeholder="C" /></label>
        <label>Firmware<input value={form.fw_version} onChange={(e) => set('fw_version', e.target.value)} placeholder="1.4.2" /></label>
      </div>
      <label>Device conditions<input value={form.conditions} onChange={(e) => set('conditions', e.target.value)} placeholder="Bench supply, Wi-Fi connect…" /></label>
      <label>Error / crash log
        <textarea className="mono log" rows={10} value={form.raw_log} onChange={(e) => set('raw_log', e.target.value)} placeholder="Paste the serial output. Any text is accepted." spellCheck={false} />
      </label>
      <label>Additional observations<textarea rows={2} value={form.observations} onChange={(e) => set('observations', e.target.value)} /></label>
    </div>
  )
}
