import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, RotateCcw } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { Tag } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Dialog } from '../components/ui/dialog'
import { Card, Meter, PageHeader, Skeleton } from '../components/ui/misc'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { api, post } from '../lib/api'
import { cn } from '../lib/cn'
import { dateLong, inr } from '../lib/format'

export default function DataPage() {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const vendors = useQuery({ queryKey: ['masters', 'vendors'], queryFn: () => api<{ items: any[]; buyer: any }>('/api/masters/vendors') })
  const pos = useQuery({ queryKey: ['masters', 'pos'], queryFn: () => api<{ items: any[] }>('/api/masters/pos') })
  const grns = useQuery({ queryKey: ['masters', 'grns'], queryFn: () => api<{ items: any[] }>('/api/masters/grns') })
  const reset = useMutation({
    mutationFn: () => post('/api/demo/reset'),
    onSuccess: () => {
      qc.invalidateQueries()
      setConfirm(false)
      toast.success('Demo data reset: runs cleared, PO balances and masters restored.')
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const buyer = vendors.data?.buyer

  return (
    <div>
      <PageHeader
        title="Reference data"
        subtitle={buyer ? `What every invoice is checked against, for ${buyer.legal_name} (GSTIN ${buyer.gstin}). Read-only: in production this comes from the ERP.` : 'What every invoice is checked against.'}
        right={
          <Dialog
            open={confirm}
            onOpenChange={setConfirm}
            title="Reset demo data?"
            description="Clears every run, review, draft and PO consumption, and restores the vendor, PO and goods-receipt masters. The policy returns to its defaults."
            trigger={<Button><RotateCcw /> Reset demo data</Button>}
          >
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => reset.mutate()} disabled={reset.isPending}>{reset.isPending ? 'Resetting…' : 'Reset everything'}</Button>
            </div>
          </Dialog>
        }
      />
      <Tabs defaultValue="pos">
        <TabsList className="mb-4">
          <TabsTrigger value="pos">Purchase orders <span className="text-[11px] text-faint">{pos.data?.items.length}</span></TabsTrigger>
          <TabsTrigger value="vendors">Vendors <span className="text-[11px] text-faint">{vendors.data?.items.length}</span></TabsTrigger>
          <TabsTrigger value="grns">Goods receipts <span className="text-[11px] text-faint">{grns.data?.items.length}</span></TabsTrigger>
        </TabsList>
        <TabsContent value="pos"><Card>{pos.isLoading ? <Loading /> : <PoTable items={pos.data!.items} />}</Card></TabsContent>
        <TabsContent value="vendors"><Card>{vendors.isLoading ? <Loading /> : <VendorTable items={vendors.data!.items} />}</Card></TabsContent>
        <TabsContent value="grns"><Card>{grns.isLoading ? <Loading /> : <GrnTable items={grns.data!.items} />}</Card></TabsContent>
      </Tabs>
    </div>
  )
}

function Loading() {
  return <div className="space-y-2 p-4">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-9" />)}</div>
}

const th = 'py-2.5 pr-3 text-left text-[11px] font-medium uppercase tracking-wide text-muted'

function PoTable({ items }: { items: any[] }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[960px] text-[13px]">
        <thead><tr>
          <th className={cn(th, 'pl-4')}>PO</th><th className={th}>Vendor</th><th className={th}>Type</th>
          <th className={cn(th, 'text-right')}>PO value</th><th className={cn(th, 'w-[260px]')}>Billed so far</th><th className={cn(th, 'text-right pr-4')}>Remaining</th>
        </tr></thead>
        <tbody className="divide-y divide-line border-t border-line">
          {items.map((p) => (
            <Fragment key={p.po_number}>
              <tr onClick={() => setOpen(open === p.po_number ? null : p.po_number)} className="cursor-pointer hover:bg-paper">
                <td className="py-2.5 pl-4 pr-3">
                  <div className="flex items-center gap-1.5">
                    <ChevronRight className={cn('size-3.5 text-faint transition-transform', open === p.po_number && 'rotate-90')} />
                    <span className="font-mono text-[12.5px] font-medium">{p.po_number}</span>
                    {p.status === 'closed' && <Tag>Closed</Tag>}
                  </div>
                  <div className="ml-5 text-[12px] text-muted">{p.title} · {dateLong(p.issue_date)}</div>
                </td>
                <td className="py-2.5 pr-3">{p.vendor_name}</td>
                <td className="py-2.5 pr-3 text-muted">{p.category === 'goods' ? 'Goods · 3-way' : 'Services · 2-way'}</td>
                <td className="py-2.5 pr-3 text-right num">{inr(p.total)}</td>
                <td className="py-2.5 pr-3">
                  <div className="flex items-center gap-2">
                    <Meter value={p.consumed_pct} className="flex-1" tone={p.consumed_pct >= 100 ? 'ink' : 'ink'} />
                    <span className="w-24 text-right text-[12px] text-muted num">{p.consumed_pct}% · {inr(p.consumed, { whole: true })}</span>
                  </div>
                </td>
                <td className="py-2.5 pr-4 text-right font-medium num">{inr(p.remaining)}</td>
              </tr>
              {open === p.po_number && (
                <tr className="bg-paper/70">
                  <td colSpan={6} className="px-4 pb-4 pt-1">
                    <table className="w-full text-[12.5px] num">
                      <thead><tr className="text-left text-[11px] uppercase tracking-wide text-muted">
                        <th className="py-1.5 pr-3 font-medium">#</th><th className="py-1.5 pr-3 font-medium">Item</th><th className="py-1.5 pr-3 font-medium">HSN/SAC</th>
                        <th className="py-1.5 pr-3 text-right font-medium">Ordered</th><th className="py-1.5 pr-3 text-right font-medium">Received</th>
                        <th className="py-1.5 pr-3 text-right font-medium">Unit price</th><th className="py-1.5 text-right font-medium">GST</th>
                      </tr></thead>
                      <tbody className="divide-y divide-line">
                        {p.lines.map((l: any) => (
                          <tr key={l.line_no}>
                            <td className="py-1.5 pr-3 text-muted">{l.line_no}</td><td className="py-1.5 pr-3">{l.description}</td>
                            <td className="py-1.5 pr-3 font-mono text-[11px]">{l.hsn_sac}</td>
                            <td className="py-1.5 pr-3 text-right">{Number(l.qty).toLocaleString('en-IN')} {l.unit}</td>
                            <td className={cn('py-1.5 pr-3 text-right', l.received !== null && Number(l.received) < Number(l.qty) && 'font-medium text-ink')}>
                              {l.received === null ? <span className="text-faint">n/a</span> : `${Number(l.received ?? 0).toLocaleString('en-IN')}${Number(l.received ?? 0) < Number(l.qty) ? ' (partial)' : ''}`}
                            </td>
                            <td className="py-1.5 pr-3 text-right">{inr(l.unit_price)}</td><td className="py-1.5 text-right">{l.gst_rate}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {p.consumption.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-2 text-[12px] text-muted">
                        Billed by:
                        {p.consumption.map((c: any, i: number) => (
                          <Link key={i} to={`/runs/${c.run_id}`} className="text-accent hover:underline">run #{c.run_id} · {inr(c.amount)} ({c.kind === 'auto' ? 'auto' : 'human'})</Link>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function VendorTable({ items }: { items: any[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[960px] text-[13px]">
        <thead><tr>
          <th className={cn(th, 'pl-4')}>Vendor</th><th className={th}>GSTIN</th><th className={th}>Bank account on file</th>
          <th className={th}>Contact on file</th><th className={th}>Status</th><th className={cn(th, 'text-right pr-4')}>Invoices</th>
        </tr></thead>
        <tbody className="divide-y divide-line border-t border-line">
          {items.map((v) => (
            <tr key={v.id} className="align-top">
              <td className="py-2.5 pl-4 pr-3">
                <div className="font-medium">{v.legal_name}</div>
                <div className="text-[12px] text-muted">{v.id} · {v.category} · {v.payment_terms_days}-day terms</div>
              </td>
              <td className="py-2.5 pr-3 font-mono text-[11.5px]">{v.gstin}</td>
              <td className="py-2.5 pr-3">
                <div className="font-mono text-[11.5px]">{v.bank_account_no}</div>
                <div className="text-[12px] text-muted">{v.bank_name} · {v.ifsc}</div>
              </td>
              <td className="py-2.5 pr-3">
                <div>{v.contact_name}</div>
                <div className="text-[12px] text-muted">{v.contact_email} · {v.contact_phone}</div>
              </td>
              <td className="py-2.5 pr-3">
                <span className={cn('inline-flex items-center gap-1.5 text-[12.5px]', v.status === 'blocked' ? 'font-semibold text-ink' : 'text-ink-2')}>
                  <span className={cn('size-1.5 rounded-full', v.status === 'blocked' ? 'bg-ink' : 'bg-line-strong')} />
                  {v.status === 'blocked' ? 'Blocked' : v.status === 'pending' ? 'Pending onboarding' : 'Approved'}
                </span>
                {v.status_note && <div className="mt-0.5 max-w-56 text-[11.5px] text-muted">{v.status_note}</div>}
              </td>
              <td className="py-2.5 pr-4 text-right num">{v.invoices}<div className="text-[12px] text-muted">{inr(v.value, { whole: true })}</div></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function GrnTable({ items }: { items: any[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-[13px] num">
        <thead><tr>
          <th className={cn(th, 'pl-4')}>Goods receipt</th><th className={th}>PO · line</th><th className={th}>Item</th>
          <th className={cn(th, 'text-right')}>Ordered</th><th className={cn(th, 'text-right')}>Received</th><th className={cn(th, 'pr-4')}>Received on</th>
        </tr></thead>
        <tbody className="divide-y divide-line border-t border-line">
          {items.map((g, i) => (
            <tr key={i}>
              <td className="py-2 pl-4 pr-3 font-mono text-[12px]">{g.grn_id}</td>
              <td className="py-2 pr-3 font-mono text-[12px]">{g.po_number} · {g.line_no}</td>
              <td className="py-2 pr-3">{g.description}</td>
              <td className="py-2 pr-3 text-right">{Number(g.qty_ordered).toLocaleString('en-IN')} {g.unit}</td>
              <td className="py-2 pr-3 text-right">{Number(g.qty_received).toLocaleString('en-IN')}{g.partial && <Tag className="ml-2">Partial</Tag>}</td>
              <td className="py-2 pr-4">{dateLong(g.received_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
