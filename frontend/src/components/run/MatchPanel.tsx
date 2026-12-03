import { cn } from '../../lib/cn'
import { inr } from '../../lib/format'
import type { RunDetail } from '../../lib/types'
import { Tag } from '../ui/badge'

export function MatchPanel({ run }: { run: RunDetail }) {
  const o = run.steps.find((s) => s.stage === 'match')?.output
  if (!o || (!o.po_number && !(o.candidates ?? []).length)) {
    const st = run.steps.find((s) => s.stage === 'match')
    return <p className="py-10 text-center text-[13px] text-muted">{st?.status === 'skipped' ? st.summary : 'No purchase-order match for this run.'}</p>
  }
  const c = o.consumption
  return (
    <div className="space-y-6">
      {o.po_number && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[13px] font-medium">{o.po_number}</span>
          <span className="text-[13px] text-ink-2">{o.po_title}</span>
          {o.po_inferred && <Tag className="border-review/40 text-review">Inferred — needs confirming</Tag>}
          <Tag>{o.match_type}</Tag>
          {(o.grns ?? []).map((g: string) => <Tag key={g} mono>{g}</Tag>)}
        </div>
      )}

      {c && <Consumption c={c} />}

      {(o.lines ?? []).length > 0 && (
        <div className="overflow-x-auto">
          <h4 className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-muted">Line by line</h4>
          <table className="w-full text-[12.5px] num">
            <thead>
              <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                <th className="py-1.5 pr-2 font-medium">Invoice line</th>
                <th className="py-1.5 pr-2 font-medium">PO line</th>
                <th className="py-1.5 pr-2 text-right font-medium">Billed</th>
                <th className="py-1.5 pr-2 text-right font-medium">{o.po_category === 'goods' ? 'Received' : 'Ordered'}</th>
                <th className="py-1.5 pr-2 text-right font-medium">Rate vs PO</th>
                <th className="py-1.5 font-medium">Result</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {o.lines.map((l: any) => (
                <tr key={l.invoice_line} className="align-top">
                  <td className="py-2 pr-2">{l.description}</td>
                  <td className="py-2 pr-2 text-muted">{l.po_line === null ? '—' : l.po_line === 'all' ? l.po_description : `#${l.po_line} ${l.po_description}`}</td>
                  <td className="py-2 pr-2 text-right">{l.invoice_qty ?? (l.status === 'bundled' ? '1 lot' : '—')}</td>
                  <td className="py-2 pr-2 text-right">{l.received_qty ?? l.po_qty ?? '—'}</td>
                  <td className="py-2 pr-2 text-right">
                    {l.invoice_price ? (
                      <>
                        {inr(l.invoice_price)}
                        {l.price_diff && Number(l.price_diff) !== 0 && (
                          <div className={cn('text-[11px]', l.status === 'price' ? 'text-rejected' : 'text-muted')}>
                            {Number(l.price_diff) > 0 ? '+' : ''}{inr(l.price_diff)} vs {inr(l.po_price)} (tol. {inr(l.tolerance)})
                          </div>
                        )}
                      </>
                    ) : l.status === 'bundled' ? inr(l.invoice_amount) : '—'}
                  </td>
                  <td className="py-2">
                    <LineStatus s={l.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(o.candidates ?? []).length > 0 && (
        <div>
          <h4 className="mb-2 text-[12px] font-semibold uppercase tracking-wide text-muted">Candidate purchase orders</h4>
          <p className="mb-2 text-[12px] text-muted">Scored on amount vs the PO balance (50%), description similarity (30%) and the PO being issued before the invoice (20%). A suggestion needs a score of at least 0.75 and a lead of 0.15 over the next PO.</p>
          <div className="space-y-2">
            {o.candidates.map((cd: any, i: number) => (
              <div key={cd.po_number} className={cn('rounded-md border px-3 py-2', i === 0 && o.suggested_po === cd.po_number ? 'border-ink/40 bg-surface' : 'border-line')}>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-[12.5px] font-medium">{cd.po_number}</span>
                  <span className="text-[12.5px] text-ink-2">{cd.title}</span>
                  {o.suggested_po === cd.po_number && <Tag>Suggested</Tag>}
                  <span className="ml-auto font-mono text-[13px] font-medium num">{cd.score.toFixed(2)}</span>
                </div>
                <div className="mt-1.5 grid grid-cols-3 gap-3">
                  {(['amount', 'description', 'date'] as const).map((k) => (
                    <div key={k}>
                      <div className="flex justify-between text-[11px] text-muted"><span className="capitalize">{k}</span><span className="num">{Math.round(cd.components[k] * 100)}%</span></div>
                      <div className="mt-0.5 h-1 overflow-hidden rounded bg-sunken"><div className="h-full bg-ink-2" style={{ width: `${cd.components[k] * 100}%` }} /></div>
                    </div>
                  ))}
                </div>
                <p className="mt-1.5 text-[11.5px] text-muted">{cd.reasons.join(' · ')}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function LineStatus({ s }: { s: string }) {
  const map: Record<string, [string, string]> = {
    ok: ['Matches', 'text-approved'],
    bundled: ['Bundled — matched on PO total', 'text-ink-2'],
    price: ['Price above tolerance', 'text-rejected'],
    qty: ['Quantity exceeds receipt', 'text-rejected'],
    unmatched: ['Not on the PO', 'text-rejected'],
  }
  const [label, cls] = map[s] ?? [s, 'text-muted']
  return <span className={cn('text-[12px] font-medium', cls)}>{label}</span>
}

export function Consumption({ c }: { c: any }) {
  const total = Number(c.po_total)
  const before = Number(c.consumed_before)
  const thisInv = Number(c.this_invoice)
  const scale = Math.max(total, before + thisInv)
  const w = (v: number) => `${(v / scale) * 100}%`
  const over = before + thisInv > Number(c.limit)
  return (
    <div className="rounded-md border border-line bg-surface p-3">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 text-[12.5px]">
        <span className="font-medium">PO balance</span>
        <span className="text-muted num">
          {inr(before)} billed before · this invoice {inr(thisInv)} · PO value {inr(total)}
        </span>
      </div>
      <div className="relative h-3 w-full overflow-hidden rounded bg-sunken">
        <div className="absolute inset-y-0 left-0 bg-ink-2" style={{ width: w(before) }} />
        <div className={cn('absolute inset-y-0', over ? 'bg-rejected' : 'bg-approved')} style={{ left: w(before), width: w(thisInv) }} />
        <div className="absolute inset-y-0 w-px bg-ink" style={{ left: w(total) }} title="PO value" />
      </div>
      <div className="mt-1.5 flex justify-between text-[11.5px] text-muted num">
        <span>After this invoice: <span className={cn('font-medium', over ? 'text-rejected' : 'text-ink')}>{c.pct_after}%</span> of the PO</span>
        {over ? <span className="font-medium text-rejected">Over by {inr(c.overage)} · {inr(c.approvable)} still payable</span> : <span>{inr(Number(c.po_total) - before - thisInv)} remains</span>}
      </div>
    </div>
  )
}
