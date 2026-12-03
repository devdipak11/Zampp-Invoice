import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileText, ListOrdered, Play, ScanLine, UploadCloud } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { DecisionBadge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardHeader, PageHeader, Skeleton } from '../components/ui/misc'
import { Tip } from '../components/ui/tooltip'
import { useQuota, useScenarios } from '../hooks/queries'
import { api, post } from '../lib/api'
import { cn } from '../lib/cn'
import type { Scenario } from '../lib/types'

type Created = { runs: { run_id: number; file_name: string }[]; rejected?: { file_name: string; error: string }[] }

export default function ProcessPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const scenarios = useScenarios()
  const quota = useQuota()
  const input = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)

  const go = (r: Created) => {
    r.rejected?.forEach((x) => toast.error(`${x.file_name}: ${x.error}`))
    qc.invalidateQueries({ queryKey: ['runs'] })
    if (r.runs.length === 1) nav(`/runs/${r.runs[0].run_id}`)
    else if (r.runs.length > 1) nav(`/batch?ids=${r.runs.map((x) => x.run_id).join(',')}`)
  }

  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const fd = new FormData()
      files.forEach((f) => fd.append('files', f))
      return api<Created>('/api/runs', { method: 'POST', body: fd })
    },
    onSuccess: go,
    onError: (e: Error) => toast.error(e.message),
  })
  const demo = useMutation({ mutationFn: (s: string) => post<Created>(`/api/runs/demo/${s}`), onSuccess: go, onError: (e: Error) => toast.error(e.message) })
  const all = useMutation({ mutationFn: () => post<Created>('/api/demo/run-all'), onSuccess: go, onError: (e: Error) => toast.error(e.message) })

  const onFiles = (list: FileList | null) => {
    const files = Array.from(list ?? [])
    if (!files.length) return
    const bad = files.filter((f) => !f.name.toLowerCase().endsWith('.pdf'))
    if (bad.length === files.length) return toast.error('Only PDF invoices can be processed.')
    upload.mutate(files)
  }

  const headline = scenarios.data?.items.filter((s) => s.group === 'headline') ?? []
  const extra = scenarios.data?.items.filter((s) => s.group === 'extra') ?? []
  const live = quota.data?.active_provider

  return (
    <div>
      <PageHeader
        title="Process an invoice"
        subtitle="Drop vendor invoices here, as received by email — digital PDFs or phone scans. Each one runs through nine checks and lands in one of four outcomes."
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div className="space-y-6">
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); onFiles(e.dataTransfer.files) }}
            onClick={() => input.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}
            className={cn(
              'flex cursor-pointer flex-col items-center justify-center rounded-lg border-[1.5px] border-dashed bg-surface px-6 py-14 text-center transition-colors',
              drag ? 'border-accent bg-accent-soft/40' : 'border-line-strong hover:border-ink/40',
            )}
          >
            <UploadCloud className="mb-3 size-8 text-muted" strokeWidth={1.5} />
            <p className="text-[15px] font-medium">{upload.isPending ? 'Uploading…' : 'Drop invoice PDFs here'}</p>
            <p className="mt-1 text-[13px] text-muted">or click to choose files · PDF only · up to 10 MB each · several at once is fine</p>
            <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => { onFiles(e.target.files); e.target.value = '' }} />
          </div>

          <Card>
            <CardHeader title="Reading service" subtitle="New uploads are read live by the language model; demo files use a stored reading so the demo never depends on API limits." />
            <div className="grid grid-cols-2 gap-x-6 gap-y-2 px-4 pb-4 text-[12.5px]">
              <Stat k="Model" v={live ? `${live}${quota.data?.active_model ? ` · ${quota.data.active_model}` : ''}` : 'Not configured — cached files only'} />
              <Stat k="Model calls today" v={quota.data?.calls_today ?? '—'} />
              <Stat k="Rate-limited (last hour)" v={quota.data?.rate_limited_last_hour ?? '—'} warn={(quota.data?.rate_limited_last_hour ?? 0) > 0} />
              <Stat k="Fallback" v={quota.data?.fallback === 'none' ? 'None' : quota.data?.fallback ?? '—'} />
              {quota.data?.last_error && (
                <div className="col-span-2">
                  <div className="text-muted">Last model error</div>
                  <div className="break-words font-mono text-[11px] text-rejected">{quota.data.last_error}</div>
                </div>
              )}
            </div>
          </Card>
        </div>

        <Card>
          <CardHeader
            title="Demo scenarios"
            subtitle="Twelve prepared invoices. Run them in order after a reset — the split-billing and resent-duplicate cases depend on the earlier runs."
            right={
              <Tip content="Queues all twelve in order and opens the batch view">
                <Button size="sm" onClick={() => all.mutate()} disabled={all.isPending}><ListOrdered /> Run all</Button>
              </Tip>
            }
          />
          <div className="px-4 pb-4">
            {scenarios.isLoading ? (
              <div className="space-y-2">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-14" />)}</div>
            ) : (
              <>
                <Group label="Headline: happy paths and the four edge cases" items={headline} onRun={(s) => demo.mutate(s)} pending={demo.isPending ? demo.variables : undefined} />
                <Group label="Also handled" items={extra} onRun={(s) => demo.mutate(s)} pending={demo.isPending ? demo.variables : undefined} />
              </>
            )}
          </div>
        </Card>
      </div>
    </div>
  )
}

function Stat({ k, v, warn }: { k: string; v: React.ReactNode; warn?: boolean }) {
  return (
    <div>
      <div className="text-muted">{k}</div>
      <div className={cn('font-medium num', warn && 'text-review')}>{v}</div>
    </div>
  )
}

function Group({ label, items, onRun, pending }: { label: string; items: Scenario[]; onRun: (s: string) => void; pending?: string }) {
  return (
    <div className="mt-2 first:mt-0">
      <div className="mb-1 mt-3 text-[11px] font-semibold uppercase tracking-wide text-muted">{label}</div>
      <ul className="divide-y divide-line">
        {items.map((s) => (
          <li key={s.scenario} className="flex items-start gap-3 py-2.5">
            <span className="mt-0.5 w-6 shrink-0 font-mono text-[12px] text-faint">{s.scenario}</span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[13.5px] font-medium">{s.title}</span>
                {s.scanned ? <ScanLine className="size-3.5 text-muted" aria-label="Scanned" /> : <FileText className="size-3.5 text-faint" aria-label="Digital PDF" />}
              </div>
              <p className="mt-0.5 text-[12.5px] leading-snug text-muted">{s.description}</p>
              <div className="mt-1.5 flex items-center gap-1.5 text-[11.5px] text-faint">
                Expected <DecisionBadge decision={s.expected_decision} size="sm" />
              </div>
            </div>
            <Button size="sm" variant="secondary" className="mt-0.5" onClick={() => onRun(s.scenario)} disabled={pending === s.scenario}>
              <Play className="size-3.5" /> Run
            </Button>
          </li>
        ))}
      </ul>
    </div>
  )
}
