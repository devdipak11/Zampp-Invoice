import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, FlaskConical, RotateCcw, Save } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { DecisionBadge, Tag } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardHeader, Empty, PageHeader, Skeleton, inputCls } from '../components/ui/misc'
import { api, post, put } from '../lib/api'
import { cn } from '../lib/cn'
import { inr } from '../lib/format'
import type { Decision, Policy } from '../lib/types'

type PolicyResp = { policy: Policy; version: string; default_version: string; is_default: boolean; default: Policy }
type SimRow = { run_id: number; file_name: string; vendor_name: string | null; total: string | null; current: Decision; proposed: Decision; changed: boolean; proposed_reasons: string[] }

type Field = { section: keyof Policy; key: string; label: string; help: string; unit?: string; step?: number; kind?: 'bool' | 'pct01' }
const GROUPS: { title: string; fields: Field[] }[] = [
  {
    title: 'Price and amount tolerances',
    fields: [
      { section: 'tolerances', key: 'unit_price_pct', label: 'Unit price tolerance', unit: '%', step: 0.1, help: 'A line may be priced above the PO by this percentage…' },
      { section: 'tolerances', key: 'unit_price_abs_inr', label: '…capped at', unit: '₹', step: 50, help: '…or this amount per unit, whichever is lower.' },
      { section: 'tolerances', key: 'po_overbill_pct', label: 'PO over-billing allowance', unit: '%', step: 0.5, help: 'All invoices on a PO together may exceed its value by this much.' },
      { section: 'tolerances', key: 'total_rounding_inr', label: 'Rounding allowance', unit: '₹', step: 0.5, help: 'Arithmetic differences up to this pass silently.' },
      { section: 'tolerances', key: 'rounding_note_inr', label: 'Small-difference band', unit: '₹', step: 1, help: 'Differences up to this are approved with a note; above it they need review.' },
    ],
  },
  {
    title: 'Approval',
    fields: [
      { section: 'approval', key: 'auto_approve_ceiling_inr', label: 'Auto-approval limit', unit: '₹', step: 10000, help: 'Invoices above this always get a human approval, even when everything matches.' },
      { section: 'approval', key: 'require_po', label: 'Require a purchase order', kind: 'bool', help: 'Never auto-approve spend without a PO.' },
      { section: 'approval', key: 'auto_approve_inferred_po', label: 'Approve on an inferred PO', kind: 'bool', help: 'If off, a PO the system suggests must be confirmed by a person.' },
    ],
  },
  {
    title: 'Duplicates and reading',
    fields: [
      { section: 'duplicates', key: 'window_days', label: 'Duplicate window', unit: 'days', step: 1, help: 'Invoices this far apart can still be flagged as the same invoice.' },
      { section: 'duplicates', key: 'invoice_no_similarity', label: 'Invoice-number similarity', unit: '%', step: 1, help: 'How alike two invoice numbers must be (with same vendor, amount and window) to be a resent copy.' },
      { section: 'extraction', key: 'min_field_confidence', label: 'Minimum reading confidence', kind: 'pct01', unit: '%', step: 1, help: 'A critical field read below this goes to review with the field highlighted.' },
    ],
  },
]

export default function PolicyPage() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['policy'], queryFn: () => api<PolicyResp>('/api/policy') })
  const [draft, setDraft] = useState<Policy | null>(null)
  const [sim, setSim] = useState<{ items: SimRow[]; changed: number; total: number } | null>(null)
  useEffect(() => { if (q.data && !draft) setDraft(structuredClone(q.data.policy)) }, [q.data, draft])

  const simulate = useMutation({ mutationFn: () => post<{ items: SimRow[]; changed: number; total: number }>('/api/policy/simulate', { policy: draft }), onSuccess: setSim, onError: (e: Error) => toast.error(e.message) })
  const save = useMutation({
    mutationFn: () => put<PolicyResp>('/api/policy', { policy: draft }),
    onSuccess: (r) => { qc.setQueryData(['policy'], r); setDraft(structuredClone(r.policy)); toast.success(`Policy saved (${r.version}). New runs use it.`) },
    onError: (e: Error) => toast.error(e.message),
  })
  const reset = useMutation({
    mutationFn: () => post<PolicyResp>('/api/policy/reset'),
    onSuccess: (r) => { qc.setQueryData(['policy'], r); setDraft(structuredClone(r.policy)); setSim(null); toast.success('Default policy restored.') },
  })

  if (q.isLoading || !draft || !q.data) return <Skeleton className="h-96" />
  const dirty = JSON.stringify(draft) !== JSON.stringify(q.data.policy)
  const get = (f: Field) => (draft[f.section] as any)[f.key]
  const set = (f: Field, v: any) => { setDraft((d) => { const n = structuredClone(d!); (n[f.section] as any)[f.key] = v; return n }); setSim(null) }
  const def = (f: Field) => (q.data.default[f.section] as any)[f.key]

  return (
    <div>
      <PageHeader
        title="Policy"
        subtitle="Every threshold the rules use. Change one, preview how past invoices would have been decided, then save. Each run records the policy version it was decided under."
        right={
          <>
            <Tag mono>{q.data.version}{q.data.is_default ? ' · default' : ' · edited'}</Tag>
            {!q.data.is_default && <Button size="sm" variant="ghost" onClick={() => reset.mutate()}><RotateCcw /> Restore defaults</Button>}
          </>
        }
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div className="space-y-5">
          {GROUPS.map((g) => (
            <Card key={g.title}>
              <CardHeader title={g.title} />
              <div className="divide-y divide-line px-4 pb-2">
                {g.fields.map((f) => {
                  const v = get(f)
                  const changed = v !== def(f)
                  return (
                    <div key={f.key} className="flex items-center gap-4 py-2.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2 text-[13px] font-medium">{f.label}{changed && <span className="text-[11px] font-normal text-accent">default {f.kind === 'pct01' ? Math.round(def(f) * 100) : String(def(f))}</span>}</div>
                        <div className="text-[12px] text-muted">{f.help}</div>
                      </div>
                      {f.kind === 'bool' ? (
                        <button
                          role="switch"
                          aria-checked={!!v}
                          onClick={() => set(f, !v)}
                          className={cn('relative h-5 w-9 shrink-0 rounded-full transition-colors cursor-pointer', v ? 'bg-ink' : 'bg-line-strong')}
                        >
                          <span className={cn('absolute top-0.5 size-4 rounded-full bg-white shadow transition-[left]', v ? 'left-[18px]' : 'left-0.5')} />
                        </button>
                      ) : (
                        <div className="flex w-36 shrink-0 items-center gap-1.5">
                          {f.unit === '₹' && <span className="text-[12px] text-muted">₹</span>}
                          <input
                            type="number"
                            step={f.step}
                            className={cn(inputCls, 'text-right num', changed && 'border-accent')}
                            value={f.kind === 'pct01' ? Math.round(v * 100) : v}
                            onChange={(e) => set(f, f.kind === 'pct01' ? Number(e.target.value) / 100 : Number(e.target.value))}
                          />
                          {f.unit !== '₹' && <span className="w-8 text-[12px] text-muted">{f.unit}</span>}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </Card>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => simulate.mutate()} disabled={simulate.isPending}><FlaskConical /> Preview impact on past invoices</Button>
            <Button variant="primary" onClick={() => save.mutate()} disabled={!dirty || save.isPending}><Save /> Save policy</Button>
            {dirty && <Button variant="ghost" onClick={() => { setDraft(structuredClone(q.data.policy)); setSim(null) }}>Discard changes</Button>}
          </div>
        </div>

        <Card className="h-fit">
          <CardHeader
            title="What-if: past invoices under this policy"
            subtitle="Re-decides every finished run from its stored extraction — no model calls, nothing is changed. Only earlier runs count for duplicates and PO balances, as they did at the time."
          />
          {!sim ? (
            <Empty icon={<FlaskConical />} title="No preview yet">Adjust a threshold and press “Preview impact”.</Empty>
          ) : sim.total === 0 ? (
            <Empty title="No processed invoices to compare">Run the demo scenarios first.</Empty>
          ) : (
            <div className="px-4 pb-4">
              <p className="mb-3 text-[13px]"><span className="font-semibold num">{sim.changed}</span> of {sim.total} invoices would be decided differently.</p>
              <ul className="divide-y divide-line">
                {[...sim.items].sort((a, b) => Number(b.changed) - Number(a.changed)).map((r) => (
                  <li key={r.run_id} className={cn('flex items-center gap-3 py-2 text-[12.5px]', !r.changed && 'opacity-55')}>
                    <Link to={`/runs/${r.run_id}`} className="w-10 font-mono text-[11.5px] text-muted hover:text-ink">#{r.run_id}</Link>
                    <div className="min-w-0 flex-1"><div className="truncate">{r.vendor_name ?? r.file_name}</div></div>
                    <span className="w-24 text-right num text-muted">{inr(r.total, { whole: true })}</span>
                    <DecisionBadge decision={r.current} size="sm" />
                    <ArrowRight className="size-3.5 text-faint" />
                    <DecisionBadge decision={r.proposed} size="sm" />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
