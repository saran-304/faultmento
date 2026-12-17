// Mirrors backend/app/schemas.py
export type Label = 'VERIFIED' | 'ENGINEER-REPORTED' | 'AI HYPOTHESIS'

export interface EvidenceRef { key: string; label: Label }
export interface Finding { id: string; text: string; detail: string; label: Label; cites: EvidenceRef[]; notes: string[] }
export interface IncidentCard {
  code: string; title: string; mcu: string; board_rev: string; fw_version: string; label: Label
  synthetic: boolean; why_similar: string; resolution_status: string
}
export interface RootCause {
  id: string; incident_code: string; root_cause: string; fix: string; verification_evidence: string
  approved_by: string | null; label: Label; source_key: string
}
export interface RuledOut { id: string; statement: string; label: Label; source: string; source_key: string | null; from_llm: boolean }
export interface EngineerNote { incident_code: string; source_key: string; verdict: string; engineer_text: string; item_text: string; label: Label }
export interface RecalledMemory {
  memory_id: string; text: string; type: string | null; document_id: string | null; incident_code: string | null
  mapped: boolean; included: boolean; cited: boolean
}
export interface ParsedFault {
  mcu_detected: string | null; fault_type: string | null; cause: string | null; core: number | null
  registers: Record<string, string>; backtrace: { pc: string; sp: string }[]; reset_reason: string | null
  task: string | null; cfsr_flags: string[]; quality: 'full' | 'partial' | 'unparsed'; notes: string[]
}
export interface InvestigationResponse {
  suggestion_id: number; incident_id: number; incident_code: string
  memory_mode: 'off' | 'on'; memory_status: string; memory_error: string | null; memory_notice: string | null
  memories_retrieved: number; memories_included: number; memories_cited_valid: number
  model: string; synthetic_data_present: boolean
  failure_summary: Finding
  error_information: { parsed: ParsedFault; log_findings: Finding[] }
  similar_incidents: IncidentCard[]; confirmed_root_causes: RootCause[]; ruled_out_hypotheses: RuledOut[]
  hypotheses: Finding[]; debugging_steps: Finding[]; engineer_feedback: EngineerNote[]
  confidence: string; uncertainty: string
  supporting_evidence: RecalledMemory[]; memory_only_facts: RecalledMemory[]; feedback_targets: string[]
}
export interface IncidentForm {
  title: string; mcu: 'ESP32' | 'STM32'; board_rev: string; fw_version: string
  conditions: string; observations: string; raw_log: string
}
export interface Incident extends Omit<IncidentForm, 'mcu'> {
  id: number; code: string; mcu: string; parsed_fault: ParsedFault; parse_quality: string
  resolution_status: string; verification_status: string; synthetic: boolean; label: Label
  created_at: string; observed_at: string | null; pattern_tag: string | null; production_lot: string | null
}
export interface SyncInfo { document_id: string; status: 'pending' | 'retained' | 'failed'; attempts: number; last_error: string | null; retained_at: string | null }
export interface IncidentDetail {
  incident: Incident
  report_sync: SyncInfo | null
  steps: { id: number; seq: number; action: string; result: string; hypothesis: string | null; hypothesis_outcome: string | null; author_role: string; document_id: string; sync: SyncInfo | null }[]
  resolution: null | { root_cause: string; fix: string; verification_evidence: string; status: string; approved_by: string | null; verified: boolean; document_id: string; sync: SyncInfo | null }
  suggestions: { id: number; memory_mode: string; model: string; memories_retrieved: number; memories_included: number; memories_cited_valid: number; memory_status: string; created_at: string }[]
  feedback: { id: number; item_ref: string; item_text: string; verdict: string; engineer_text: string; evidence: string | null; author_role: string; document_id: string; sync: SyncInfo | null }[]
}
export interface Health { status: string; database: string; hindsight: 'ok' | 'unavailable' | 'not_configured'; groq: string; bank_id: string }
export interface FeedbackResult { feedback_id: number; retention_status: 'retained' | 'failed' | 'pending'; document_id: string; error: string | null }
