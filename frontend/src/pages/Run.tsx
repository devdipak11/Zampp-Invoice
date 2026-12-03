import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ExternalLink, Radio, ScanLine } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { DecisionBanner } from '../components/run/DecisionBanner'
import { FIELD_LABELS, FieldsTable } from '../components/run/FieldsTable'
import { MatchPanel } from '../components/run/MatchPanel'
import { PdfViewer, type Box } from '../components/run/PdfViewer'
import { RuleLine, Stepper } from '../components/run/Stepper'
import { Tag } from '../components/ui/badge'
import { Card, Empty, Skeleton } from '../components/ui/misc'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { Tip } from '../components/ui/tooltip'
import { useRunStream } from '../hooks/useRunStream'
import { api, authedUrl } from '../lib/api'
import { cn } from '../lib/cn'
import { DECISION_LABEL, ms, sourceLabel, when } from '../lib/format'
import type { Policy } from '../lib/types'

export default function RunPage() {
  const id = Number(useParams().id)
  const { data: run, isLoading, error, live } = useRunStream(id)
  const policy = useQuery({ queryKey: ['policy'], queryFn: () => api<{ policy: Policy }>('/api/policy') })
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [tab, setTab] = useState('document')
  const [focus, setFocus] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)

  // Auto-expand the first stage that needs attention once the run is decided.
  const done = run?.status === 'completed'
  useEffect(() => {
    if (!done || !run) return
    const first = run.steps.find((s) => s.status === 'failed') ?? run.steps.find((s) => s.status === 'warned' && s.stage !== 'decide')
    if (first) setOpen((o) => (o.size ? o : new Set([first.stage])))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done])

  const boxes: Record<string, Box> = useMemo(() => run?.steps.find((s) => s.stage === 'extract')?.output?.evidence_boxes ?? {}, [run])

  if (isLoading) return <RunSkeleton />
  if (error || !run) {
    return <Card><Empty title="Run not found">It may have been cleared by a demo reset.</Empty></Card>
  }

  const current = run.steps.find((s) => s.status === 'running')
  const doneCount = run.steps.filter((s) => !['pending', 'running'].includes(s.status)).length
  const threshold = policy.data?.policy.extraction.min_field_confidence ?? 0.8
  const expectedOk = run.expected && run.decision === run.expected.expected_decision

  const toggle = (s: string) =>
    setOpen((o) => {
      const n = new Set(o)
      if (n.has(s)) n.delete(s)
      else n.add(s)
      return n
    })
  const locate = (f: string) => {
    setTab('document')
    setFocus(null)
    setTimeout(() => setFocus(f), 30)
  }

  return (
    <div>
      <Link to="/" className="mb-3 inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink"><ChevronLeft className="size-3.5" /> Dashboard</Link>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate font-serif text-[24px] font-medium leading-tight">{run.file_name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <Tag mono>Run #{run.id}</Tag>
            <Tag>{{ upload: 'Uploaded', demo: 'Demo scenario', api: 'API', email: 'Email intake' }[run.source]}</Tag>
            {run.doc_kind && <Tag>{run.doc_kind === 'scanned' ? <><ScanLine className="size-3" /> Scanned image</> : run.doc_kind === 'mixed' ? 'Partly scanned' : 'Digital PDF'}</Tag>}
            {run.extraction_source && (
              <Tip content={run.extraction_source === 'live' ? 'Fields were read by the language model during this run.' : 'Demo files are pre-read so the demo works even when the model API is slow or rate-limited. Every new upload is read live.'}>
                <Tag className={cn(run.extraction_source === 'live' ? 'border-ink/30 text-ink' : 'text-muted')}>{run.extraction_source === 'live' ? 'Live model call' : sourceLabel(run.extraction_source)}</Tag>
              </Tip>
            )}
            {run.duration_ms !== null && <Tag className="num">Processed in {ms(run.duration_ms)}</Tag>}
            <span className="ml-1 text-[12px] text-faint">{when(run.created_at)}</span>
          </div>
        </div>
        <a href={authedUrl(`/api/runs/${run.id}/file`)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink">
          Open original PDF <ExternalLink className="size-3.5" />
        </a>
      </div>

      {run.status === 'completed' || run.status === 'failed' ? (
        <>
          <DecisionBanner run={run} />
          {run.expected && (
            <p className="mt-2 text-[12px] text-muted">
              Demo scenario {run.expected.scenario} — {run.expected.title}. Expected: {DECISION_LABEL[run.expected.expected_decision]}
              {expectedOk ? ' ✓' : ` · got ${run.decision ? DECISION_LABEL[run.decision] : '—'} (scenarios are order-dependent: reset and run in sequence)`}
            </p>
          )}
        </>
      ) : (
        <section className="rounded-lg border border-line bg-surface px-5 py-4">
          <div className="flex items-center gap-3">
            <span className="relative flex size-2.5"><span className="absolute inline-flex size-full animate-ping rounded-full bg-accent/60" /><span className="relative inline-flex size-2.5 rounded-full bg-accent" /></span>
            <span className="text-[14px] font-medium">{run.status === 'queued' ? 'Waiting in the queue…' : `Processing — ${current?.label ?? 'starting'}`}</span>
            <span className="ml-auto text-[12px] text-muted num">{doneCount} of 9 stages</span>
          </div>
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-sunken">
            <div className="h-full rounded-full bg-ink transition-[width] duration-300" style={{ width: `${(doneCount / 9) * 100}%` }} />
          </div>
        </section>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(340px,5fr)_7fr]">
        <Card className="h-fit p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-[13.5px] font-semibold">Pipeline</h2>
            {live ? (
              <span className="inline-flex items-center gap-1 text-[11.5px] text-accent"><Radio className="size-3.5" /> Live</span>
            ) : (
              <span className="text-[11.5px] text-faint">Click a stage for its checks</span>
            )}
          </div>
          <Stepper run={run} open={open} onToggle={toggle} />
        </Card>

        <Card className="min-w-0 p-5">
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="mb-4">
              <TabsTrigger value="document">Document</TabsTrigger>
              <TabsTrigger value="fields">Extracted fields</TabsTrigger>
              <TabsTrigger value="match">PO match</TabsTrigger>
              <TabsTrigger value="checks">All checks <span className="text-[11px] text-faint num">{run.rules.length}</span></TabsTrigger>
              {tab === 'document' && Object.keys(boxes).length > 0 && (
                <label className="ml-auto flex cursor-pointer items-center gap-1.5 pb-2 text-[12px] text-muted">
                  <input type="checkbox" className="accent-[#9c6b1c]" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
                  Show where each field was read
                </label>
              )}
            </TabsList>
            <TabsContent value="document" forceMount className="data-[state=inactive]:hidden">
              <PdfViewer url={authedUrl(`/api/runs/${run.id}/file`)} boxes={boxes} focus={focus} showAll={showAll} labels={FIELD_LABELS} />
              {run.doc_kind === 'scanned' && <p className="mt-2 text-[11.5px] text-muted">Scanned page: no text layer, so field locations can't be highlighted. The model read the image directly.</p>}
            </TabsContent>
            <TabsContent value="fields">
              <FieldsTable run={run} threshold={threshold} onLocate={locate} boxes={boxes} />
            </TabsContent>
            <TabsContent value="match">
              <MatchPanel run={run} />
            </TabsContent>
            <TabsContent value="checks">
              {run.rules.length === 0 ? (
                <p className="py-10 text-center text-[13px] text-muted">Checks appear here as each stage finishes.</p>
              ) : (
                <ul className="divide-y divide-line">
                  {[...run.rules].sort((a, b) => rank(a) - rank(b)).map((r, i) => <RuleLine key={r.rule_id + i} rule={r} />)}
                </ul>
              )}
            </TabsContent>
          </Tabs>
        </Card>
      </div>
    </div>
  )
}

function rank(r: { outcome: string; severity: string }) {
  return ({ fail: 0, warn: 1, pass: 2 } as Record<string, number>)[r.outcome] * 10 + ({ critical: 0, high: 1, low: 2, info: 3 } as Record<string, number>)[r.severity]
}

function RunSkeleton() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-8 w-80" />
      <Skeleton className="h-28 w-full" />
      <div className="grid gap-6 lg:grid-cols-[5fr_7fr]">
        <Skeleton className="h-[520px]" />
        <Skeleton className="h-[520px]" />
      </div>
    </div>
  )
}
