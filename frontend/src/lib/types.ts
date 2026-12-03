export type Decision = 'AUTO_APPROVED' | 'NEEDS_REVIEW' | 'NEEDS_INFO' | 'REJECTED'
export type FinalDecision = Decision | 'APPROVED'
export type StepStatus = 'pending' | 'running' | 'passed' | 'warned' | 'failed' | 'skipped'

export interface RunBrief {
  id: number
  file_name: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  decision: Decision | null
  final_decision: FinalDecision | null
  severity: 'critical' | 'high' | 'normal' | null
  reason_codes: string[]
  vendor_id: string | null
  vendor_name: string | null
  invoice_number: string | null
  total: string | null
  duration_ms: number | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  source: 'upload' | 'demo' | 'api' | 'email'
  scenario: string | null
  doc_kind: string | null
  pages: number
  extraction_source: 'live' | 'cache' | 'cache_bootstrap' | null
  review_question: string | null
  suggested_action: string | null
  suggested_po: string | null
  summary: string | null
  summary_source: string | null
  policy_version: string | null
  error: string | null
  llm_provider: string | null
  tokens_in: number
  tokens_out: number
}

export interface Step {
  stage: string
  order: number
  label: string
  status: StepStatus
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  summary: string | null
  notes: string | null
  output?: Record<string, any>
}

export interface Rule {
  rule_id: string
  title: string
  stage: string
  outcome: 'pass' | 'warn' | 'fail'
  severity: 'info' | 'low' | 'high' | 'critical'
  message: string
  evidence: Record<string, any>
}

export interface DraftItem {
  id: number
  kind: 'vendor_email' | 'erp_payload'
  purpose: string
  to: string | null
  subject: string | null
  body: string
  created_at: string
}

export interface ReviewItem {
  id: number
  reviewer_name: string
  action: 'approve' | 'confirm_po' | 'reject' | 'request_info'
  note: string
  confirmed_po: string | null
  approved_amount: string | null
  created_at: string
}

export interface RunDetail extends RunBrief {
  file_hash: string
  steps: Step[]
  rules: Rule[]
  invoice: {
    invoice_number: string | null
    invoice_date: string | null
    po_number: string | null
    po_inferred: boolean
    subtotal: string | null
    tax_total: string | null
    total: string | null
    extraction: Record<string, any>
  } | null
  drafts: DraftItem[]
  reviews: ReviewItem[]
  consumption: { po_number: string; amount: string; kind: string; created_at: string }[]
  expected: Scenario | null
}

export interface Scenario {
  file: string
  scenario: string
  group: 'headline' | 'extra'
  title: string
  description: string
  expected_decision: Decision
  expected_reasons: string[]
  vendor_id: string
  scanned: boolean
}

export interface Stats {
  processed: number
  auto_approved: number
  auto_approval_rate: number | null
  in_review: number
  awaiting_vendor: number
  approved_total: number
  human_approved: number
  rejected: number
  value_processed: string
  value_held: string
  value_approved: string
  median_duration_ms: number | null
  running: number
  queued: number
  decisions_by_day: ({ date: string } & Record<Decision, number>)[]
  decision_counts: Record<Decision, number>
  top_hold_reasons: { rule_id: string; label: string; count: number }[]
}

export interface RuleInfo {
  rule_id: string
  stage: string
  title: string
  short: string
  checks: string
  why: string
}

export interface Health {
  status: string
  db: string
  database: string
  extraction_mode: string
  explain_mode: string
  llm_configured: boolean
  passcode_required: boolean
  queue: number
}

export interface Quota {
  active_provider: string | null
  active_model: string | null
  fallback: string
  configured: Record<string, boolean>
  extraction_mode: string
  explain_mode: string
  calls_today: number
  ok_today: number
  rate_limited_last_hour: number
  rate_limited_today: number
  last_call_at: string | null
  last_call_status: string | null
  last_error: string | null
  last_error_at: string | null
  avg_tokens_in_per_extraction: number | null
  avg_tokens_out_per_extraction: number | null
  measured_extractions: number
  est_cost_usd_per_invoice_paid_tier: number | null
  price_configured: boolean
}

export type Policy = {
  tolerances: { unit_price_pct: number; unit_price_abs_inr: number; total_rounding_inr: number; rounding_note_inr: number; po_overbill_pct: number }
  duplicates: { window_days: number; invoice_no_similarity: number }
  extraction: { min_field_confidence: number; max_pages: number }
  approval: { require_po: boolean; auto_approve_inferred_po: boolean; auto_approve_ceiling_inr: number }
  po_inference: { min_score: number; min_margin: number; weights: { amount: number; description: number; date: number } }
  vendor_match: { name_similarity: number }
  critical_fields: string[]
}
