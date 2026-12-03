import { useQuery } from '@tanstack/react-query'
import { FileUp } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { RunsTable } from '../components/RunsTable'
import { Button } from '../components/ui/button'
import { Card, CardHeader, PageHeader, Skeleton } from '../components/ui/misc'
import { useStats } from '../hooks/queries'
import { api } from '../lib/api'
import { cn } from '../lib/cn'
import { DECISION_LABEL, DECISION_ORDER, inrCompact, ms, pct } from '../lib/format'
import type { Decision } from '../lib/types'

const MARK: Record<Decision, string> = {
  AUTO_APPROVED: 'var(--color-mark-approved)',
  NEEDS_REVIEW: 'var(--color-mark-review)',
  NEEDS_INFO: 'var(--color-mark-info)',
  REJECTED: 'var(--color-mark-rejected)',
}
const AXIS = { fontSize: 11.5, fill: '#6b7079', fontFamily: 'IBM Plex Sans' }

export default function DashboardPage() {
  const nav = useNavigate()
  const stats = useStats()
  const vendors = useQuery({ queryKey: ['masters', 'vendors'], queryFn: () => api<{ items: { id: string; legal_name: string }[] }>('/api/masters/vendors') })
  const s = stats.data

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="Every invoice that came in, what the system decided and why."
        right={<Button variant="primary" onClick={() => nav('/new')}><FileUp /> Process invoice</Button>}
      />

      <div className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
        <Tile label="Invoices processed" value={s?.processed} sub={s ? `${s.running + s.queued > 0 ? `${s.running + s.queued} in progress · ` : ''}${s.rejected} rejected` : undefined} loading={!s} />
        <Tile label="Auto-approval rate" value={s ? pct(s.auto_approval_rate) : undefined} sub={s ? `${s.auto_approved} with no human touch` : undefined} loading={!s} />
        <Tile label="In review" value={s?.in_review} sub={s ? `${s.awaiting_vendor} waiting on the vendor` : undefined} loading={!s} accent={!!s && s.in_review > 0} onClick={() => nav('/review')} />
        <Tile label="Value processed" value={s ? inrCompact(s.value_processed) : undefined} sub={s ? `${inrCompact(s.value_approved)} approved` : undefined} loading={!s} />
        <Tile label="Value on hold" value={s ? inrCompact(s.value_held) : undefined} sub="in review or waiting on vendor" loading={!s} />
        <Tile label="Median processing time" value={s ? ms(s.median_duration_ms) : undefined} sub="upload to decision" loading={!s} />
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-[3fr_2fr]">
        <Card>
          <CardHeader title="Decisions by day" subtitle="Machine decision when each invoice arrived (IST)." right={<Legend />} />
          <div className="h-[230px] px-2 pb-3">
            {!s ? <Skeleton className="mx-3 h-full" /> : s.decisions_by_day.length === 0 ? <NoData /> : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={s.decisions_by_day} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#ece9e2" />
                  <XAxis dataKey="date" tickLine={false} axisLine={{ stroke: '#e3e0d8' }} tick={AXIS} tickFormatter={(d) => new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} />
                  <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS} width={36} />
                  <Tooltip cursor={{ fill: 'rgb(29 35 43 / 0.04)' }} content={<DayTip />} />
                  {DECISION_ORDER.map((d, i) => (
                    <Bar key={d} dataKey={d} stackId="a" fill={MARK[d]} maxBarSize={24} stroke="#fff" strokeWidth={2}
                      radius={i === DECISION_ORDER.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} isAnimationActive={false} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="Why invoices were held" subtitle="The deciding reason for each invoice not auto-approved." />
          <div className="h-[230px] px-2 pb-3">
            {!s ? <Skeleton className="mx-3 h-full" /> : s.top_hold_reasons.length === 0 ? <NoData text="Nothing held yet." /> : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={s.top_hold_reasons} layout="vertical" margin={{ top: 4, right: 28, left: 8, bottom: 0 }}>
                  <XAxis type="number" hide allowDecimals={false} />
                  <YAxis type="category" dataKey="label" width={196} tickLine={false} axisLine={false} tick={{ ...AXIS, fill: '#3a414b' }} />
                  <Tooltip cursor={{ fill: 'rgb(29 35 43 / 0.04)' }} content={<ReasonTip />} />
                  <Bar dataKey="count" maxBarSize={16} radius={[0, 4, 4, 0]} isAnimationActive={false}>
                    {s.top_hold_reasons.map((r) => <Cell key={r.rule_id} fill="#3a414b" />)}
                    <LabelList dataKey="count" position="right" style={{ fontSize: 11.5, fill: '#3a414b', fontFamily: 'IBM Plex Sans' }} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Invoices" subtitle="Click a row to open the run: every stage, the evidence and the decision." />
        <RunsTable vendors={vendors.data?.items ?? []} />
      </Card>
    </div>
  )
}

function Tile({ label, value, sub, loading, accent, onClick }: {
  label: string
  value?: React.ReactNode
  sub?: string
  loading?: boolean
  accent?: boolean
  onClick?: () => void
}) {
  return (
    <div onClick={onClick} className={cn('bg-surface px-4 py-3.5', onClick && 'cursor-pointer hover:bg-paper')}>
      <div className="text-[12px] text-muted">{label}</div>
      {loading ? <Skeleton className="mt-2 h-7 w-20" /> : (
        <div className={cn('mt-1 font-serif text-[26px] leading-tight num', accent ? 'text-review' : 'text-ink')}>{value ?? '—'}</div>
      )}
      {sub && <div className="mt-0.5 truncate text-[11.5px] text-faint">{sub}</div>}
    </div>
  )
}

function Legend() {
  return (
    <div className="flex flex-wrap justify-end gap-x-3 gap-y-1 pt-0.5">
      {DECISION_ORDER.map((d) => (
        <span key={d} className="inline-flex items-center gap-1.5 text-[11.5px] text-ink-2">
          <span className="size-2.5 rounded-[3px]" style={{ background: MARK[d] }} />
          {DECISION_LABEL[d]}
        </span>
      ))}
    </div>
  )
}

function DayTip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null
  const total = payload.reduce((a: number, p: any) => a + (p.value ?? 0), 0)
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-[12px] shadow-md">
      <div className="mb-1 font-medium">{new Date(label).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })} · {total} invoices</div>
      {[...payload].reverse().map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2 text-ink-2">
          <span className="size-2 rounded-[2px]" style={{ background: p.fill }} />
          <span className="flex-1">{DECISION_LABEL[p.dataKey as Decision]}</span>
          <span className="num font-medium">{p.value}</span>
        </div>
      ))}
    </div>
  )
}

function ReasonTip({ active, payload }: any) {
  if (!active || !payload?.length) return null
  const p = payload[0].payload
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-[12px] shadow-md">
      <div className="font-medium">{p.label}</div>
      <div className="text-muted"><span className="font-mono text-[11px]">{p.rule_id}</span> · {p.count} invoice{p.count === 1 ? '' : 's'}</div>
    </div>
  )
}

function NoData({ text = 'No invoices yet.' }: { text?: string }) {
  return <div className="flex h-full items-center justify-center text-[13px] text-faint">{text}</div>
}
