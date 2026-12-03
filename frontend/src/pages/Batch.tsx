import { useQuery } from '@tanstack/react-query'
import { ChevronLeft } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { DecisionBadge } from '../components/ui/badge'
import { Card, PageHeader } from '../components/ui/misc'
import { api } from '../lib/api'
import { cn } from '../lib/cn'
import { inr, ms } from '../lib/format'
import type { RunBrief, StepStatus } from '../lib/types'

type Row = RunBrief & { steps: { stage: string; label: string; status: StepStatus }[] }

const DOT: Record<StepStatus, string> = {
  pending: 'bg-line',
  running: 'bg-accent animate-pulse',
  passed: 'bg-ink-2',
  warned: 'bg-review',
  failed: 'bg-rejected',
  skipped: 'bg-line-strong',
}

export default function BatchPage() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const ids = (params.get('ids') ?? '').split(',').filter(Boolean)
  const q = useQuery({
    queryKey: ['batch', ids.join(',')],
    queryFn: () => api<{ items: Row[] }>(`/api/runs?ids=${ids.join(',')}&with_steps=true&page_size=200`),
    refetchInterval: (query) => (query.state.data?.items.every((r) => r.status === 'completed' || r.status === 'failed') ? false : 700),
    enabled: ids.length > 0,
  })
  const rows = [...(q.data?.items ?? [])].sort((a, b) => a.id - b.id)
  const done = rows.filter((r) => r.status === 'completed' || r.status === 'failed').length
  return (
    <div>
      <Link to="/new" className="mb-3 inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink"><ChevronLeft className="size-3.5" /> Process invoice</Link>
      <PageHeader title="Batch" subtitle={`${done} of ${ids.length} invoices processed. They run one at a time, in the order received.`} />
      <div className="mb-4 h-1 overflow-hidden rounded-full bg-sunken">
        <div className="h-full bg-ink transition-[width] duration-300" style={{ width: `${ids.length ? (done / ids.length) * 100 : 0}%` }} />
      </div>
      <Card>
        <ul className="divide-y divide-line">
          {rows.map((r) => {
            const current = r.steps.find((s) => s.status === 'running')
            return (
              <li key={r.id} onClick={() => nav(`/runs/${r.id}`)} className="grid cursor-pointer grid-cols-[44px_minmax(0,1.6fr)_minmax(150px,1fr)_120px_130px] items-center gap-3 px-4 py-3 hover:bg-paper">
                <span className="font-mono text-[12px] text-faint">#{r.id}</span>
                <div className="min-w-0">
                  <div className="truncate text-[13px] font-medium">{r.file_name}</div>
                  <div className="truncate text-[12px] text-muted">{r.vendor_name ?? (r.status === 'queued' ? 'Queued' : current?.label ?? '…')}</div>
                </div>
                <div className="flex items-center gap-1" aria-label="Stage progress">
                  {r.steps.map((s) => <span key={s.stage} title={`${s.label}: ${s.status}`} className={cn('h-2 flex-1 rounded-sm', DOT[s.status])} />)}
                </div>
                <span className="text-right text-[13px] num">{inr(r.total)}</span>
                <div className="flex items-center justify-end gap-2">
                  {r.status === 'completed' ? <DecisionBadge decision={r.final_decision} size="sm" critical={r.severity === 'critical'} /> : <span className="text-[12px] text-muted">{r.status === 'queued' ? 'Queued' : 'Running'}</span>}
                  <span className="w-12 text-right text-[11.5px] text-faint num">{r.duration_ms !== null ? ms(r.duration_ms) : ''}</span>
                </div>
              </li>
            )
          })}
        </ul>
      </Card>
    </div>
  )
}
