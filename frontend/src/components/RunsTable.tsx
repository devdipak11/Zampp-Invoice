import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Inbox, Mail, Search, Upload as UploadIcon } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useRules } from '../hooks/queries'
import { api } from '../lib/api'
import { cn } from '../lib/cn'
import { inr, ms, when } from '../lib/format'
import type { RunBrief } from '../lib/types'
import { DecisionBadge } from './ui/badge'
import { Button } from './ui/button'
import { Empty, Skeleton, inputCls } from './ui/misc'
import { Tip } from './ui/tooltip'

const FILTERS = [
  { key: '', label: 'All' },
  { key: 'AUTO_APPROVED,APPROVED', label: 'Approved' },
  { key: 'NEEDS_REVIEW', label: 'Needs review' },
  { key: 'NEEDS_INFO', label: 'Needs info' },
  { key: 'REJECTED', label: 'Rejected' },
]

export function RunsTable({ vendors }: { vendors: { id: string; legal_name: string }[] }) {
  const nav = useNavigate()
  const rules = useRules()
  const [decision, setDecision] = useState('')
  const [vendor, setVendor] = useState('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ page: String(page), page_size: '15' })
  if (decision) params.set('decision', decision)
  if (vendor) params.set('vendor', vendor)
  if (q.trim()) params.set('q', q.trim())
  const runs = useQuery({
    queryKey: ['runs', decision, vendor, q, page],
    queryFn: () => api<{ items: RunBrief[]; total: number }>(`/api/runs?${params}`),
    placeholderData: keepPreviousData,
  })
  const total = runs.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / 15))
  const filtered = !!(decision || vendor || q)

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <div className="flex items-center rounded-md border border-line bg-paper p-0.5">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              onClick={() => { setDecision(f.key); setPage(1) }}
              className={cn('rounded px-2.5 py-1 text-[12.5px] cursor-pointer', decision === f.key ? 'bg-surface font-medium text-ink shadow-[0_0_0_1px_var(--color-line)]' : 'text-muted hover:text-ink')}
            >
              {f.label}
            </button>
          ))}
        </div>
        <select className={cn(inputCls, 'w-auto py-1')} value={vendor} onChange={(e) => { setVendor(e.target.value); setPage(1) }} aria-label="Vendor">
          <option value="">All vendors</option>
          {vendors.map((v) => <option key={v.id} value={v.id}>{v.legal_name}</option>)}
        </select>
        <div className="relative ml-auto w-full max-w-64">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
          <input className={cn(inputCls, 'py-1 pl-8')} placeholder="Search file, vendor, invoice no." value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
        </div>
      </div>

      {runs.isLoading ? (
        <div className="space-y-2 p-4">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-9" />)}</div>
      ) : (runs.data?.items.length ?? 0) === 0 ? (
        filtered ? <Empty icon={<Search />} title="No invoices match these filters" /> : (
          <Empty icon={<Inbox />} title="No invoices processed yet" action={<Button variant="primary" onClick={() => nav('/new')}>Process an invoice</Button>}>
            Upload an invoice or run the prepared demo set to see results here.
          </Empty>
        )
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-[13px]">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-wide text-muted">
                <th className="px-4 py-2.5 font-medium">Received</th>
                <th className="py-2.5 pr-3 font-medium">Vendor · file</th>
                <th className="py-2.5 pr-3 font-medium">Invoice no.</th>
                <th className="py-2.5 pr-3 text-right font-medium">Amount</th>
                <th className="py-2.5 pr-3 font-medium">Decision</th>
                <th className="py-2.5 pr-3 font-medium">Top reason</th>
                <th className="py-2.5 pr-4 text-right font-medium">Time</th>
              </tr>
            </thead>
            <tbody className={cn('divide-y divide-line border-t border-line', runs.isFetching && 'opacity-80')}>
              {runs.data!.items.map((r) => {
                const top = r.reason_codes[0]
                return (
                  <tr key={r.id} onClick={() => nav(`/runs/${r.id}`)} className="cursor-pointer hover:bg-paper">
                    <td className="whitespace-nowrap px-4 py-2.5 text-muted">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11.5px] text-faint">#{r.id}</span>
                        {when(r.created_at)}
                        {r.source === 'email' && <Tip content="Arrived by email"><Mail className="size-3.5" /></Tip>}
                        {r.source === 'upload' && <Tip content="Uploaded"><UploadIcon className="size-3.5 text-faint" /></Tip>}
                      </div>
                    </td>
                    <td className="max-w-[300px] py-2.5 pr-3">
                      <div className="truncate font-medium text-ink">{r.vendor_name ?? <span className="font-normal text-muted">Unknown sender</span>}</div>
                      <div className="truncate text-[12px] text-muted">{r.file_name}</div>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[12px]">{r.invoice_number ?? <span className="text-faint">—</span>}</td>
                    <td className="py-2.5 pr-3 text-right num">{inr(r.total)}</td>
                    <td className="py-2.5 pr-3">
                      {r.status === 'completed' || r.status === 'failed' ? (
                        <DecisionBadge decision={r.final_decision} critical={r.severity === 'critical' && r.final_decision === 'NEEDS_REVIEW'} size="sm" />
                      ) : (
                        <span className="text-[12px] text-accent">{r.status === 'queued' ? 'Queued' : 'Processing…'}</span>
                      )}
                    </td>
                    <td className="max-w-[220px] truncate py-2.5 pr-3 text-[12.5px] text-ink-2">
                      {top ? rules.data?.[top]?.short ?? top : <span className="text-faint">—</span>}
                    </td>
                    <td className="py-2.5 pr-4 text-right text-muted num">{ms(r.duration_ms)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {total > 15 && (
        <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-[12.5px] text-muted">
          <span className="num">{(page - 1) * 15 + 1}–{Math.min(page * 15, total)} of {total}</span>
          <div className="flex gap-1">
            <Button size="icon" variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} aria-label="Previous page"><ChevronLeft /></Button>
            <Button size="icon" variant="ghost" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page"><ChevronRight /></Button>
          </div>
        </div>
      )}
    </div>
  )
}
