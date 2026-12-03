import { CheckCircle2, ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { RuleChip } from '../components/RuleChip'
import { ReviewActions } from '../components/run/ReviewActions'
import { DecisionBadge } from '../components/ui/badge'
import { Card, Empty, PageHeader, Skeleton } from '../components/ui/misc'
import { useQueueCounts } from '../hooks/queries'
import { cn } from '../lib/cn'
import { inr, when } from '../lib/format'
import type { RunBrief } from '../lib/types'

type QItem = RunBrief & { awaiting_vendor: boolean; reasons: { rule_id: string; message: string; evidence: Record<string, any> }[] }

const FILTERS = [
  { key: 'all', label: 'All open' },
  { key: 'critical', label: 'Critical' },
  { key: 'review', label: 'Needs review' },
  { key: 'vendor', label: 'Waiting on vendor' },
] as const

export default function ReviewPage() {
  const q = useQueueCounts()
  const [filter, setFilter] = useState<(typeof FILTERS)[number]['key']>('all')
  const items = (q.data?.items ?? []) as QItem[]
  const shown = items.filter((i) =>
    filter === 'all' ? true : filter === 'critical' ? i.severity === 'critical' && !i.awaiting_vendor : filter === 'review' ? !i.awaiting_vendor : i.awaiting_vendor,
  )
  const c = q.data?.counts
  return (
    <div>
      <PageHeader
        title="Review queue"
        subtitle="Invoices the rules could not settle on their own. Each card asks one specific question; critical risks come first, then oldest first."
      />
      <div className="mb-5 flex flex-wrap items-center gap-2">
        {FILTERS.map((f) => {
          const n = f.key === 'all' ? items.length : f.key === 'critical' ? c?.critical : f.key === 'review' ? c?.review : c?.awaiting_vendor
          return (
            <button
              key={f.key}
              onClick={() => setFilter(f.key)}
              className={cn('rounded-full border px-3 py-1 text-[12.5px] cursor-pointer', filter === f.key ? 'border-ink bg-ink text-paper' : 'border-line bg-surface text-ink-2 hover:border-line-strong')}
            >
              {f.label} <span className="ml-1 opacity-70 num">{n ?? 0}</span>
            </button>
          )
        })}
      </div>
      {q.isLoading ? (
        <div className="space-y-4">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-48" />)}</div>
      ) : shown.length === 0 ? (
        <Card><Empty icon={<CheckCircle2 />} title="Nothing waiting">{items.length ? 'No invoices match this filter.' : 'Every processed invoice has been decided.'}</Empty></Card>
      ) : (
        <div className="space-y-4">{shown.map((it) => <QueueCard key={it.id} item={it} />)}</div>
      )}
    </div>
  )
}

function QueueCard({ item }: { item: QItem }) {
  const top = item.reasons[0]
  const critical = item.severity === 'critical'
  return (
    <Card className={cn('overflow-hidden border-l-4', critical ? 'border-l-rejected' : item.awaiting_vendor ? 'border-l-info' : 'border-l-review')}>
      <div className="px-5 py-4">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <DecisionBadge decision={item.final_decision} critical={critical} size="sm" />
          <span className="text-[14px] font-medium">{item.vendor_name ?? 'Unknown sender'}</span>
          <span className="font-mono text-[12px] text-muted">{item.invoice_number ?? 'no invoice no.'}</span>
          <span className="font-serif text-[17px] num">{inr(item.total)}</span>
          <span className="ml-auto flex items-center gap-3 text-[12px] text-faint">
            waiting {when(item.finished_at)}
            <Link to={`/runs/${item.id}`} className="inline-flex items-center gap-1 text-muted hover:text-ink">Run #{item.id} <ExternalLink className="size-3" /></Link>
          </span>
        </div>

        {item.awaiting_vendor ? (
          <p className="mt-3 text-[14px] text-ink">
            {top?.message ?? 'Waiting for the vendor to reply.'}
            <span className="mt-1 block text-[12.5px] text-muted">An email to the vendor's contact on file has been drafted. Record what comes back, or close it out.</span>
          </p>
        ) : (
          <>
            <p className="mt-3 text-[15px] font-medium leading-snug text-ink">{item.review_question}</p>
            {item.suggested_action && <p className="mt-1.5 text-[13px] text-ink-2"><span className="text-muted">Suggested:</span> {item.suggested_action}</p>}
          </>
        )}

        {!item.awaiting_vendor && <KeyEvidence item={item} />}

        <div className="mt-3 flex flex-wrap gap-1.5">
          {item.reasons.map((r) => <RuleChip key={r.rule_id} id={r.rule_id} />)}
        </div>
        <div className="mt-4 border-t border-line pt-3.5">
          <ReviewActions run={item} reasons={item.reasons} compact />
        </div>
      </div>
    </Card>
  )
}

/** The two or three facts a reviewer needs for the top reason, without opening the run. */
function KeyEvidence({ item }: { item: QItem }) {
  const top = item.reasons[0]
  if (!top) return null
  const e = top.evidence
  let facts: [string, string][] = []
  switch (top.rule_id) {
    case 'R-PO-04':
      facts = [['PO', e.po_number], ['PO value', inr(e.po_total)], ['Already billed', inr(e.consumed_before)], ['This invoice', inr(e.this_invoice)], ['Over by', inr(e.overage)]]
      break
    case 'R-VEN-03':
      facts = [['Account on invoice', `${e.invoice_account} · ${e.invoice_ifsc}`], ['Account on file', `${e.master_account} · ${e.master_ifsc}`], ['Verify with', `${e.contact_name ?? ''} ${e.contact_phone ?? ''}`]]
      break
    case 'R-PO-05':
      facts = [['Suggested PO', `${e.suggested?.po_number} — ${e.suggested?.title}`], ['Match score', Number(e.suggested?.score ?? 0).toFixed(2)], ['Runner-up', e.runner_up ? `${e.runner_up.po_number} (${Number(e.runner_up.score).toFixed(2)})` : 'none']]
      break
    case 'R-GST-02':
      facts = [['Expected', e.expected], ['Charged', e.charged], ['Supplier state', stateName(e.vendor_state)], ['Our state', stateName(e.buyer_state)]]
      break
    default:
      return <p className="mt-2 text-[12.5px] text-muted">{top.message}</p>
  }
  return (
    <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 rounded-md bg-paper px-3.5 py-2.5 sm:grid-cols-3 lg:grid-cols-5">
      {facts.map(([k, v]) => (
        <div key={k}>
          <dt className="text-[11px] uppercase tracking-wide text-muted">{k}</dt>
          <dd className="mt-0.5 text-[13px] font-medium text-ink num">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

const STATES: Record<string, string> = { '06': 'Haryana', '07': 'Delhi', '27': 'Maharashtra', '29': 'Karnataka', '33': 'Tamil Nadu', '24': 'Gujarat', '09': 'Uttar Pradesh' }
function stateName(code: string) {
  return STATES[code] ? `${STATES[code]} (${code})` : code
}
