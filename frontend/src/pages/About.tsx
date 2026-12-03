import { useQuery } from '@tanstack/react-query'
import { BookOpen, Calculator, Scale } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Card, CardHeader, KV, PageHeader, Skeleton } from '../components/ui/misc'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { useQuota, useRules } from '../hooks/queries'
import { api } from '../lib/api'
import { inr, when } from '../lib/format'
import type { Policy } from '../lib/types'

const STAGES: [string, string][] = [
  ['Receive', 'Checks it is a real PDF under 10 MB, fingerprints it (SHA-256) and counts pages.'],
  ['Read document', 'Detects whether there is a text layer or it is a scan, and renders page thumbnails.'],
  ['Extract', 'The language model reads every field with a confidence score and the exact text it read it from. One call per invoice.'],
  ['Validate', 'Required fields, line maths, totals and GST: right tax type for the states involved, right amount, valid GSTIN.'],
  ['Vendor check', 'Finds the vendor by GSTIN, name or alias; blocks blocked vendors; compares bank details with the master.'],
  ['Duplicate check', 'Same file, same invoice number, or a resent copy (same vendor, amount and window, near-identical number).'],
  ['PO & receipt match', 'Explicit or inferred PO; prices within tolerance; quantities within what was received; running total across invoices.'],
  ['Decide', 'A fixed order of rules turns the results into one decision. No model involved.'],
  ['Explain & act', 'Writes a plain-English summary from the rule results, drafts vendor emails, prepares the ERP posting.'],
]

const ASSUMPTIONS = [
  'Indian GST context; amounts in INR only; one buying entity (Acme Foods, Haryana).',
  'Every invoice needs a PO by policy; an inferred PO is a suggestion a person confirms.',
  'Goods are matched three-way (PO + goods receipt); services two-way (PO only).',
  'Credit notes, proformas, quotations and statements are out of scope and rejected with a note to the sender.',
  'Emails are drafted, never sent automatically, and always go to the contact in the vendor master.',
  'Tolerances are typical AP defaults and editable on the Policy page.',
  'Email intake is simulated by upload (an IMAP inbox and a webhook are supported); the goods-receipt table stands in for a receiving system.',
  'Demo invoices are synthetic. On a free model tier the provider may use prompts to improve its products; a real deployment would use a paid or private tier.',
]

export default function AboutPage() {
  const rules = useRules()
  const quota = useQuota()
  const policy = useQuery({ queryKey: ['policy'], queryFn: () => api<{ policy: Policy; version: string }>('/api/policy') })
  const p = policy.data?.policy
  return (
    <div>
      <PageHeader title="How it works" subtitle="What happens to an invoice between arriving and being decided — and why each decision can be trusted." />

      <section className="mb-8 grid gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-3">
        {[
          { icon: BookOpen, t: 'The model reads', d: 'Only where judgment on messy input is needed: reading arbitrary layouts and phone scans, and suggesting a PO when none is quoted. Every field comes with a confidence score and the text it was read from.' },
          { icon: Scale, t: 'Rules decide', d: 'Every approve, hold or reject comes from fixed, versioned, tested rules with the thresholds below. The same invoice under the same policy always gets the same decision. The model never sees the decision logic and cannot override it.' },
          { icon: Calculator, t: 'The model explains', d: 'A short summary is written from the rule results only, so a manager can read why without opening the evidence. If the model is unavailable, a template writes it instead.' },
        ].map((x) => (
          <div key={x.t} className="bg-surface p-5">
            <x.icon className="mb-3 size-5 text-accent" strokeWidth={1.8} />
            <h3 className="font-serif text-[18px] font-medium">{x.t}</h3>
            <p className="mt-1.5 text-[13px] leading-relaxed text-ink-2">{x.d}</p>
          </div>
        ))}
      </section>

      <div className="mb-6 grid gap-6 xl:grid-cols-[3fr_2fr]">
        <Card>
          <CardHeader title="Process map" subtitle="The nine stages, and the order in which outcomes take precedence." />
          <div className="px-4 pb-4"><ProcessMap /></div>
        </Card>
        <Card className="h-fit">
          <CardHeader title="The nine stages" />
          <ol className="space-y-2.5 px-4 pb-4">
            {STAGES.map(([t, d], i) => (
              <li key={t} className="flex gap-3">
                <span className="mt-px flex size-5 shrink-0 items-center justify-center rounded-full border border-line-strong text-[10.5px] font-medium text-muted num">{i + 1}</span>
                <div><div className="text-[13px] font-medium">{t}</div><div className="text-[12.5px] text-muted">{d}</div></div>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Current policy" subtitle={policy.data ? `Version ${policy.data.version}` : undefined} />
          <div className="divide-y divide-line px-4 pb-3">
            {!p ? <Skeleton className="h-40" /> : (
              <>
                <KV k="Unit price tolerance" v={`${p.tolerances.unit_price_pct}% or ${inr(p.tolerances.unit_price_abs_inr, { whole: true })}, whichever is lower`} />
                <KV k="PO over-billing allowance" v={`${p.tolerances.po_overbill_pct}%`} />
                <KV k="Rounding allowance" v={inr(p.tolerances.total_rounding_inr)} />
                <KV k="Auto-approval limit" v={inr(p.approval.auto_approve_ceiling_inr, { whole: true })} />
                <KV k="PO required" v={p.approval.require_po ? 'Yes' : 'No'} />
                <KV k="Approve on inferred PO" v={p.approval.auto_approve_inferred_po ? 'Yes' : 'No — a person confirms'} />
                <KV k="Duplicate window" v={`${p.duplicates.window_days} days`} />
                <KV k="Invoice-number similarity" v={`${p.duplicates.invoice_no_similarity}%`} />
                <KV k="Minimum reading confidence" v={`${Math.round(p.extraction.min_field_confidence * 100)}%`} />
              </>
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="Reading service health" subtitle="Free-tier model limits are low; demo files never depend on them." />
          <div className="divide-y divide-line px-4 pb-3">
            {!quota.data ? <Skeleton className="h-40" /> : (
              <>
                <KV k="Active provider" v={quota.data.active_provider ? `${quota.data.active_provider}` : 'None configured'} />
                <KV k="Model" v={quota.data.active_model ?? '—'} mono />
                <KV k="Fallback" v={quota.data.fallback === 'none' ? 'None' : quota.data.fallback} />
                <KV k="Model calls today" v={quota.data.calls_today} />
                <KV k="Rate-limited (hour / today)" v={`${quota.data.rate_limited_last_hour} / ${quota.data.rate_limited_today}`} />
                <KV k="Avg tokens per invoice" v={quota.data.avg_tokens_in_per_extraction !== null ? `${quota.data.avg_tokens_in_per_extraction?.toLocaleString('en-IN')} in · ${quota.data.avg_tokens_out_per_extraction?.toLocaleString('en-IN')} out (${quota.data.measured_extractions} measured)` : 'No live readings yet'} />
                <KV k="Est. cost per invoice (paid tier)" v={quota.data.est_cost_usd_per_invoice_paid_tier !== null ? `$${quota.data.est_cost_usd_per_invoice_paid_tier.toFixed(5)}` : quota.data.price_configured ? 'Needs a live reading' : 'Set prices in env to estimate'} />
                <KV k="Cost today" v="₹0 — free tier" />
                {quota.data.last_error && (
                  <div className="py-1.5 text-[12px]">
                    <div className="text-muted">Last model error ({when(quota.data.last_error_at)})</div>
                    <div className="mt-0.5 break-words font-mono text-[11px] text-rejected">{quota.data.last_error}</div>
                  </div>
                )}
              </>
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="Assumptions" />
          <ul className="space-y-2 px-4 pb-4 text-[12.5px] leading-snug text-ink-2">
            {ASSUMPTIONS.map((a) => <li key={a} className="flex gap-2"><span className="mt-[7px] size-1 shrink-0 rounded-full bg-faint" />{a}</li>)}
          </ul>
        </Card>
      </div>

      <Card>
        <CardHeader title="Rule catalogue" subtitle="Every check has a stable ID, which appears on runs and in the audit trail." />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-[12.5px]">
            <thead><tr className="text-left text-[11px] uppercase tracking-wide text-muted">
              <th className="px-4 py-2 font-medium">ID</th><th className="py-2 pr-3 font-medium">Check</th><th className="py-2 pr-3 font-medium">What it checks</th><th className="py-2 pr-4 font-medium">Why it matters</th>
            </tr></thead>
            <tbody className="divide-y divide-line border-t border-line">
              {Object.values(rules.data ?? {}).map((r) => (
                <tr key={r.rule_id} className="align-top">
                  <td className="whitespace-nowrap px-4 py-2 font-mono text-[11.5px] text-muted">{r.rule_id}</td>
                  <td className="py-2 pr-3 font-medium">{r.title}</td>
                  <td className="py-2 pr-3 text-ink-2">{r.checks}</td>
                  <td className="py-2 pr-4 text-muted">{r.why}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function ProcessMap() {
  const q = useQuery({ queryKey: ['process-map'], queryFn: () => api<{ diagrams: string[] }>('/api/process-map'), staleTime: Infinity })
  const [svgs, setSvgs] = useState<string[]>([])
  const [failed, setFailed] = useState(false)
  const n = useRef(0)
  useEffect(() => {
    if (!q.data?.diagrams.length) return
    let cancelled = false
    import('mermaid').then(async ({ default: mermaid }) => {
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'base',
        fontFamily: 'IBM Plex Sans',
        themeVariables: { primaryColor: '#ffffff', primaryBorderColor: '#8a8f98', primaryTextColor: '#1d232b', lineColor: '#8a8f98', fontSize: '13px', tertiaryColor: '#f6f5f1' },
        flowchart: { curve: 'basis', padding: 10 },
      })
      try {
        const out: string[] = []
        for (const d of q.data.diagrams) {
          const { svg } = await mermaid.render(`pm-${n.current++}`, d)
          out.push(svg)
        }
        if (!cancelled) setSvgs(out)
      } catch {
        if (!cancelled) setFailed(true)
      }
    }).catch(() => setFailed(true))
    return () => { cancelled = true }
  }, [q.data])
  if (failed) return <p className="text-[13px] text-muted">The diagram could not be drawn. See docs/PROCESS_MAP.md.</p>
  if (!svgs.length) return <Skeleton className="h-[520px]" />
  return (
    <Tabs defaultValue="0">
      <TabsList className="mb-3">
        <TabsTrigger value="0">Pipeline</TabsTrigger>
        {svgs[1] && <TabsTrigger value="1">Decision precedence</TabsTrigger>}
      </TabsList>
      {svgs.map((s, i) => (
        <TabsContent key={i} value={String(i)}>
          <div className="mx-auto max-w-[640px] [&_svg]:mx-auto [&_svg]:h-auto [&_svg]:max-w-full" dangerouslySetInnerHTML={{ __html: s }} />
        </TabsContent>
      ))}
    </Tabs>
  )
}
