import { ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { authedUrl } from '../../lib/api'
import { cn } from '../../lib/cn'
import { inr, ms, sourceLabel } from '../../lib/format'
import type { Rule, RunDetail, Step } from '../../lib/types'
import { Tag } from '../ui/badge'
import { StepIcon } from './StepIcon'

const MONEY_KEYS = /(total|amount|subtotal|tax|remaining|consumed|overage|approvable|limit|this_invoice|after|expected|printed|lines_sum|charged|difference|ceiling|extra_cost|cgst|sgst|igst)$/

export function Stepper({ run, open, onToggle }: { run: RunDetail; open: Set<string>; onToggle: (s: string) => void }) {
  const rulesByStage = new Map<string, Rule[]>()
  for (const r of run.rules) {
    const list = rulesByStage.get(r.stage) ?? []
    list.push(r)
    rulesByStage.set(r.stage, list)
  }
  return (
    <ol className="relative">
      {run.steps.map((s, i) => (
        <StepRow
          key={s.stage}
          step={s}
          run={run}
          last={i === run.steps.length - 1}
          rules={rulesByStage.get(s.stage) ?? []}
          open={open.has(s.stage)}
          onToggle={() => onToggle(s.stage)}
        />
      ))}
    </ol>
  )
}

function StepRow({ step, run, rules, last, open, onToggle }: {
  step: Step
  run: RunDetail
  rules: Rule[]
  last: boolean
  open: boolean
  onToggle: () => void
}) {
  const idle = step.status === 'pending'
  const issues = rules.filter((r) => r.outcome !== 'pass')
  const expandable = !idle && step.status !== 'running'
  return (
    <li className="relative pl-10">
      {!last && (
        <span
          className={cn('absolute left-[12.5px] top-[30px] bottom-0 w-px', step.status === 'pending' ? 'bg-line' : 'bg-line-strong')}
          aria-hidden
        />
      )}
      <StepIcon status={step.status} className="absolute left-0 top-[3px]" />
      <button
        type="button"
        onClick={expandable ? onToggle : undefined}
        className={cn('group w-full pb-4 text-left', expandable && 'cursor-pointer')}
        aria-expanded={open}
      >
        <div className="flex items-baseline gap-2">
          <span className={cn('text-[13.5px] font-medium', idle ? 'text-faint' : 'text-ink')}>{step.label}</span>
          {issues.length > 0 && (
            <span className="text-[11.5px] text-muted">
              {issues.filter((r) => r.outcome === 'fail').length > 0
                ? `${issues.filter((r) => r.outcome === 'fail').length} failed`
                : `${issues.length} note${issues.length > 1 ? 's' : ''}`}
            </span>
          )}
          <span className="ml-auto flex items-center gap-1.5 text-[11.5px] text-faint num">
            {step.status === 'running' ? 'running…' : step.duration_ms !== null ? ms(step.duration_ms) : ''}
            {expandable && (
              <ChevronRight className={cn('size-3.5 transition-transform group-hover:text-ink', open && 'rotate-90')} />
            )}
          </span>
        </div>
        <p
          key={step.status}
          className={cn('stage-in mt-0.5 text-[12.5px] leading-snug', step.status === 'failed' ? 'text-rejected' : 'text-muted', idle && 'text-faint')}
        >
          {idle ? 'Waiting' : step.status === 'running' ? 'Working on it…' : step.summary}
        </p>
      </button>
      {open && expandable && (
        <div className="stage-in -mt-2 mb-4 rounded-md border border-line bg-paper/60 p-3">
          <StageExtra step={step} run={run} />
          {rules.length > 0 ? (
            <ul className="divide-y divide-line">
              {rules.map((r, i) => (
                <RuleLine key={r.rule_id + i} rule={r} />
              ))}
            </ul>
          ) : (
            step.stage !== 'explain' && step.stage !== 'read' && <p className="text-[12px] text-muted">No rules ran in this step.</p>
          )}
          {step.notes && <pre className="mt-2 whitespace-pre-wrap font-mono text-[11px] text-rejected">{step.notes}</pre>}
        </div>
      )}
    </li>
  )
}

export function RuleLine({ rule }: { rule: Rule }) {
  const [show, setShow] = useState(false)
  const ev = Object.entries(rule.evidence ?? {}).filter(([k]) => !k.endsWith('_full'))
  const pill = {
    pass: 'text-approved',
    warn: rule.severity === 'high' || rule.severity === 'critical' ? 'text-review' : 'text-muted',
    fail: 'text-rejected',
  }[rule.outcome]
  return (
    <li className="py-2 first:pt-0 last:pb-0">
      <div className="flex items-start gap-2.5">
        <span className={cn('mt-px w-9 shrink-0 text-[10.5px] font-semibold uppercase tracking-wide', pill)}>
          {rule.outcome === 'pass' ? 'Pass' : rule.outcome === 'warn' ? 'Note' : 'Fail'}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-[12.5px] font-medium text-ink">{rule.title}</span>
            <span className="font-mono text-[10.5px] text-faint">{rule.rule_id}</span>
            {rule.severity === 'critical' && rule.outcome !== 'pass' && (
              <span className="text-[10.5px] font-semibold uppercase tracking-wide text-rejected">critical</span>
            )}
          </div>
          <p className="mt-0.5 text-[12.5px] leading-snug text-ink-2">{rule.message}</p>
          {ev.length > 0 && (
            <button type="button" onClick={() => setShow((v) => !v)} className="mt-1 text-[11.5px] text-accent hover:underline cursor-pointer">
              {show ? 'Hide evidence' : 'Evidence'}
            </button>
          )}
          {show && <Evidence entries={ev} />}
        </div>
      </div>
    </li>
  )
}

function Evidence({ entries }: { entries: [string, any][] }) {
  return (
    <dl className="mt-1.5 grid grid-cols-[minmax(110px,auto)_1fr] gap-x-3 gap-y-0.5 rounded border border-line bg-surface p-2 text-[11.5px]">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k.replace(/_/g, ' ')}</dt>
          <dd className="min-w-0 break-words font-mono text-[11px] text-ink-2">{fmtValue(k, v)}</dd>
        </div>
      ))}
    </dl>
  )
}

function fmtValue(k: string, v: any): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'string' && MONEY_KEYS.test(k) && /^-?\d+(\.\d+)?$/.test(v)) return inr(v)
  if (Array.isArray(v)) {
    if (v.every((x) => typeof x !== 'object')) return v.join(', ')
    return v.map((x) => (typeof x === 'object' ? Object.entries(x).map(([a, b]) => `${a}: ${typeof b === 'object' ? JSON.stringify(b) : b}`).join(' · ') : String(x))).join('\n')
  }
  if (typeof v === 'object') return Object.entries(v).filter(([a]) => a !== 'reasons' && a !== 'components').map(([a, b]) => `${a}: ${typeof b === 'object' ? JSON.stringify(b) : b}`).join(' · ')
  return String(v)
}

function StageExtra({ step, run }: { step: Step; run: RunDetail }) {
  const o = step.output ?? {}
  if (step.stage === 'read' && o.thumbnails?.length) {
    return (
      <div className="mb-3">
        <div className="flex gap-2">
          {o.thumbnails.map((t: string, i: number) => (
            <img key={t} src={authedUrl(`/api/runs/${run.id}/thumbs/${i + 1}`)} alt={`Page ${i + 1}`} className="h-28 rounded border border-line bg-white" />
          ))}
        </div>
        <p className="mt-2 text-[11.5px] text-muted">
          Characters on the text layer, per page: <span className="font-mono">{(o.chars_per_page ?? []).join(', ')}</span>
          {o.doc_kind === 'scanned' && ' — no text layer, so the model reads the page image.'}
        </p>
      </div>
    )
  }
  if (step.stage === 'extract' && o.source) {
    return (
      <div className="mb-3 flex flex-wrap gap-1.5">
        <Tag>{sourceLabel(o.source)}</Tag>
        {o.provider && <Tag>{o.provider}{o.model ? ` · ${o.model}` : ''}</Tag>}
        {o.tokens_in > 0 && <Tag className="num">{o.tokens_in.toLocaleString('en-IN')} in / {o.tokens_out.toLocaleString('en-IN')} out tokens</Tag>}
        {o.attempts?.length > 1 && <Tag>{o.attempts.length} attempts</Tag>}
        {o.source === 'cache_bootstrap' && (
          <p className="w-full text-[11.5px] text-muted">
            This demo file uses a stored reference reading. New uploads are read live by the language model.
          </p>
        )}
      </div>
    )
  }
  if (step.stage === 'duplicates' && o.compared !== undefined) {
    return <p className="mb-2 text-[11.5px] text-muted">Compared against {o.compared} earlier invoice{o.compared === 1 ? '' : 's'}.</p>
  }
  if (step.stage === 'explain' && o.drafts) {
    return (
      <p className="mb-1 text-[12px] text-ink-2">
        {o.drafts.length ? `Created: ${o.drafts.map((d: string) => d.replace(/_/g, ' ')).join(', ')}.` : 'No drafts needed.'} Summary written by{' '}
        {o.summary_source === 'llm' ? 'the language model from the rule results' : 'a template from the rule results'}.
      </p>
    )
  }
  return null
}
