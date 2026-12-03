import { Crosshair } from 'lucide-react'
import { cn } from '../../lib/cn'
import { inr } from '../../lib/format'
import type { RunDetail } from '../../lib/types'
import { Tip } from '../ui/tooltip'

export const FIELD_LABELS: Record<string, string> = {
  document_type: 'Document type',
  vendor_name: 'Vendor',
  vendor_gstin: 'Vendor GSTIN',
  bill_to_gstin: 'Billed-to GSTIN',
  invoice_number: 'Invoice number',
  invoice_date: 'Invoice date',
  po_reference: 'PO reference',
  subtotal: 'Taxable value',
  tax_total: 'Tax',
  total: 'Total',
  bank_account_no: 'Bank account',
  bank_ifsc: 'IFSC',
  notes_on_invoice: 'Note to customer',
}
const CRITICAL = new Set(['vendor_name', 'invoice_number', 'invoice_date', 'total'])

function valueOf(ext: Record<string, any>, field: string): string {
  const v = ext ?? {}
  switch (field) {
    case 'vendor_name': return v.vendor?.name
    case 'vendor_gstin': return v.vendor?.gstin
    case 'bill_to_gstin': return v.bill_to?.gstin
    case 'bank_account_no': return v.bank?.account_no
    case 'bank_ifsc': return v.bank?.ifsc
    case 'document_type': return (v.document_type ?? '').replace(/_/g, ' ')
    case 'subtotal': case 'tax_total': case 'total': return v[field] ? inr(v[field]) : ''
    default: return v[field]
  }
}

export function FieldsTable({ run, threshold, onLocate, boxes }: {
  run: RunDetail
  threshold: number
  onLocate: (field: string) => void
  boxes: Record<string, unknown>
}) {
  const ext = run.invoice?.extraction ?? run.steps.find((s) => s.stage === 'extract')?.output?.extraction
  if (!ext) return <p className="py-10 text-center text-[13px] text-muted">Nothing was extracted for this run.</p>
  const meta: Record<string, { confidence: number; evidence: string; page: number }> = ext.field_meta ?? {}
  const fields = Object.keys(FIELD_LABELS)
  const lines: any[] = ext.line_items ?? []
  return (
    <div>
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
            <th className="py-2 pr-3 font-medium">Field</th>
            <th className="py-2 pr-3 font-medium">Value</th>
            <th className="w-[112px] py-2 pr-3 font-medium">Confidence</th>
            <th className="py-2 font-medium">Read from</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {fields.map((f) => {
            const m = meta[f]
            const value = valueOf(ext, f)
            const conf = m?.confidence
            const absent = !value
            const low = conf !== undefined && conf < threshold && !absent
            const criticalMissing = absent && CRITICAL.has(f)
            return (
              <tr key={f} className={cn('align-top', low && 'bg-review-soft/60', criticalMissing && 'bg-info-soft/50')}>
                <td className="py-2 pr-3 text-muted">
                  {FIELD_LABELS[f]}
                  {CRITICAL.has(f) && <span className="ml-1 text-faint" title="Critical field">*</span>}
                </td>
                <td className={cn('py-2 pr-3 font-medium text-ink', f.includes('gstin') || f.includes('bank') ? 'font-mono text-[11.5px]' : '')}>
                  {absent ? <span className="font-normal italic text-muted">{criticalMissing ? 'Not on the invoice' : 'Not shown'}</span> : value}
                </td>
                <td className="py-2 pr-3">
                  {conf !== undefined && !absent ? <Confidence value={conf} threshold={threshold} /> : <span className="text-faint">—</span>}
                </td>
                <td className="py-2">
                  <div className="flex items-start gap-1.5">
                    <span className="line-clamp-2 font-mono text-[11px] text-ink-2">{m?.evidence ? `“${m.evidence}”` : ''}</span>
                    {boxes[f] ? (
                      <Tip content="Show on the document">
                        <button onClick={() => onLocate(f)} className="ml-auto shrink-0 rounded p-0.5 text-muted hover:bg-sunken hover:text-accent cursor-pointer" aria-label={`Show ${FIELD_LABELS[f]} on the document`}>
                          <Crosshair className="size-3.5" />
                        </button>
                      </Tip>
                    ) : null}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <h4 className="mb-2 mt-6 text-[12px] font-semibold uppercase tracking-wide text-muted">Line items ({lines.length})</h4>
      <div className="overflow-x-auto">
        <table className="w-full text-[12.5px]">
          <thead>
            <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
              <th className="py-1.5 pr-2 font-medium">#</th>
              <th className="py-1.5 pr-2 font-medium">Description</th>
              <th className="py-1.5 pr-2 font-medium">HSN/SAC</th>
              <th className="py-1.5 pr-2 text-right font-medium">Qty</th>
              <th className="py-1.5 pr-2 text-right font-medium">Rate</th>
              <th className="py-1.5 pr-2 text-right font-medium">Amount</th>
              <th className="py-1.5 text-right font-medium">GST</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line num">
            {lines.map((l, i) => (
              <tr key={i}>
                <td className="py-1.5 pr-2 text-muted">{i + 1}</td>
                <td className="py-1.5 pr-2">{l.description}</td>
                <td className="py-1.5 pr-2 font-mono text-[11px]">{l.hsn_sac}</td>
                <td className="py-1.5 pr-2 text-right">{l.qty ?? '—'} <span className="text-muted">{l.unit}</span></td>
                <td className="py-1.5 pr-2 text-right">{inr(l.unit_price)}</td>
                <td className="py-1.5 pr-2 text-right">{inr(l.amount)}</td>
                <td className="py-1.5 text-right">{l.gst_rate != null ? `${l.gst_rate}%` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-3 rounded-md bg-sunken/70 px-3 py-2 text-[12px] num">
        <div><span className="text-muted">CGST</span> {inr(ext.cgst)}</div>
        <div><span className="text-muted">SGST</span> {inr(ext.sgst)}</div>
        <div><span className="text-muted">IGST</span> {inr(ext.igst)}</div>
      </div>
      <p className="mt-3 text-[11.5px] text-muted">
        Fields below {Math.round(threshold * 100)}% confidence are highlighted amber; a critical field read with low confidence sends the invoice to review.
      </p>
    </div>
  )
}

function Confidence({ value, threshold }: { value: number; threshold: number }) {
  const low = value < threshold
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-14 overflow-hidden rounded-full bg-sunken">
        <div className={cn('h-full rounded-full', low ? 'bg-review' : 'bg-ink-2')} style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
      <span className={cn('text-[11.5px] num', low ? 'font-medium text-review' : 'text-muted')}>{Math.round(value * 100)}%</span>
    </div>
  )
}
