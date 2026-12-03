import { ArrowRight, CircleCheck, RotateCcw, UserCheck } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { post } from '../../lib/api'
import { cn } from '../../lib/cn'
import { DECISION_LABEL, decisionTone, inr, when } from '../../lib/format'
import type { RunDetail } from '../../lib/types'
import { DecisionBadge } from '../ui/badge'
import { Button } from '../ui/button'
import { RuleChip } from '../RuleChip'
import { EmailDialog, PayloadDialog } from './Drafts'
import { ReviewActions } from './ReviewActions'

const BORDER = { approved: 'border-l-approved', review: 'border-l-review', info: 'border-l-info', rejected: 'border-l-rejected', none: 'border-l-line-strong' }
const ACTION_LABEL: Record<string, string> = { approve: 'approved', confirm_po: 'confirmed the PO and approved', reject: 'rejected', request_info: 'asked the vendor for information' }

export function DecisionBanner({ run }: { run: RunDetail }) {
  const nav = useNavigate()
  const [deciding, setDeciding] = useState(false)
  const tone = decisionTone(run.final_decision)
  const ruleById = Object.fromEntries(run.rules.map((r) => [r.rule_id, r]))
  const notes = run.decision === 'AUTO_APPROVED' ? run.rules.filter((r) => r.outcome === 'warn' && r.severity !== 'info') : []
  const emails = run.drafts.filter((d) => d.kind === 'vendor_email')
  const payload = [...run.drafts].reverse().find((d) => d.kind === 'erp_payload')
  const review = run.reviews[run.reviews.length - 1]
  const open = run.final_decision === 'NEEDS_REVIEW' || run.final_decision === 'NEEDS_INFO'
  const overridden = run.final_decision !== run.decision
  const reasons = run.reason_codes.map((c) => ruleById[c]).filter(Boolean)
  const dup = run.rules.find((r) => ['R-DUP-01', 'R-DUP-02', 'R-DUP-03'].includes(r.rule_id) && r.outcome === 'fail' && r.evidence?.original_run)

  const rerun = async () => {
    try {
      const r = await post<{ runs: { run_id: number }[] }>(`/api/runs/${run.id}/rerun`)
      nav(`/runs/${r.runs[0].run_id}`)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  return (
    <section className={cn('stage-in rounded-lg border border-line border-l-4 bg-surface', BORDER[tone])}>
      <div className="px-5 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <DecisionBadge decision={run.final_decision} critical={run.severity === 'critical' && open} />
          {run.total && <span className="font-serif text-[20px] num">{inr(run.total)}</span>}
          {run.vendor_name && <span className="text-[13px] text-muted">{run.vendor_name}{run.invoice_number ? ` · ${run.invoice_number}` : ''}</span>}
        </div>

        <p className="mt-2.5 max-w-4xl text-[14.5px] leading-relaxed text-ink">{run.summary}</p>

        {reasons.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[11.5px] uppercase tracking-wide text-muted">Reasons</span>
            {reasons.map((r) => <RuleChip key={r.rule_id} id={r.rule_id} tone={r.outcome === 'fail' ? 'fail' : 'warn'} />)}
          </div>
        )}
        {notes.length > 0 && (
          <ul className="mt-3 space-y-1 text-[12.5px] text-ink-2">
            {notes.map((n) => (
              <li key={n.rule_id} className="flex gap-2"><CircleCheck className="mt-0.5 size-3.5 shrink-0 text-approved" /> <span><span className="text-muted">Note ·</span> {n.message}</span></li>
            ))}
          </ul>
        )}

        {overridden && review && (
          <div className="mt-4 flex flex-wrap items-center gap-2 rounded-md bg-sunken/70 px-3 py-2 text-[12.5px]">
            <span className="text-muted">Machine decision</span>
            <span className="font-medium">{DECISION_LABEL[run.decision!]}</span>
            <ArrowRight className="size-3.5 text-muted" />
            <span className="text-muted">Human decision</span>
            <span className="font-medium">{DECISION_LABEL[run.final_decision!]}</span>
            <span className="text-muted">by</span>
            <span className="inline-flex items-center gap-1 font-medium"><UserCheck className="size-3.5" />{review.reviewer_name}</span>
            <span className="text-muted">— “{review.note}”</span>
            {review.approved_amount && run.total && review.approved_amount !== run.total && (
              <span className="text-muted">· approved {inr(review.approved_amount)} of {inr(run.total)}</span>
            )}
            <span className="ml-auto text-faint">{when(review.created_at)}</span>
          </div>
        )}
        {!overridden && review && (
          <p className="mt-3 text-[12.5px] text-muted">{review.reviewer_name} {ACTION_LABEL[review.action]} — “{review.note}”</p>
        )}

        {open && run.review_question && run.final_decision === 'NEEDS_REVIEW' && (
          <div className="mt-4 rounded-md border border-line bg-paper/70 p-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">The question for you</div>
            <p className="mt-1 text-[14px] font-medium leading-snug text-ink">{run.review_question}</p>
            {run.suggested_action && <p className="mt-1.5 text-[13px] text-ink-2"><span className="text-muted">Suggested:</span> {run.suggested_action}</p>}
            {deciding && (
              <div className="mt-3 border-t border-line pt-3">
                <ReviewActions run={run} reasons={reasons} onDone={() => setDeciding(false)} />
              </div>
            )}
          </div>
        )}
        {open && run.final_decision === 'NEEDS_INFO' && run.suggested_action && (
          <p className="mt-3 text-[13px] text-ink-2"><span className="text-muted">Next step:</span> {run.suggested_action}</p>
        )}
        {run.decision === 'REJECTED' && run.suggested_action && !overridden && (
          <p className="mt-3 text-[13px] text-ink-2"><span className="text-muted">Next step:</span> {run.suggested_action}</p>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-2">
          {open && !deciding && (
            <Button variant="primary" size="sm" onClick={() => setDeciding(true)}>Decide now</Button>
          )}
          {emails.map((d) => <EmailDialog key={d.id} draft={d} />)}
          {payload && <PayloadDialog draft={payload} />}
          {open && <Button size="sm" variant="ghost" onClick={() => nav('/review')}>Open review queue <ArrowRight /></Button>}
          {run.reason_codes.includes('R-SYS-01') && <Button size="sm" onClick={rerun}><RotateCcw /> Run again</Button>}
          {dup && (
            <Button size="sm" variant="ghost" onClick={() => nav(`/runs/${dup.evidence.original_run}`)}>
              View original run #{dup.evidence.original_run} <ArrowRight />
            </Button>
          )}
        </div>
      </div>
    </section>
  )
}
