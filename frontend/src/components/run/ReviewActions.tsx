import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, MailQuestion, ShieldAlert, X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { post } from '../../lib/api'
import { cn } from '../../lib/cn'
import { DECISION_LABEL, inr } from '../../lib/format'
import type { FinalDecision, RunBrief } from '../../lib/types'
import { Button } from '../ui/button'
import { inputCls } from '../ui/misc'

const REVIEWER_KEY = 'matchbook.reviewer'

type Reason = { rule_id: string; evidence: Record<string, any> }

export function ReviewActions({ run, reasons, compact, onDone }: {
  run: RunBrief
  reasons: Reason[]
  compact?: boolean
  onDone?: (decision: FinalDecision) => void
}) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [name, setName] = useState(() => localStorage.getItem(REVIEWER_KEY) ?? '')
  const [verified, setVerified] = useState(false)
  const top = reasons[0]
  const over = reasons.find((r) => r.rule_id === 'R-PO-04')
  const bank = reasons.find((r) => r.rule_id === 'R-VEN-03')
  const suggestedPo = run.suggested_po
  const awaitingVendor = run.final_decision === 'NEEDS_INFO'

  const m = useMutation({
    mutationFn: (body: Record<string, unknown>) => post<RunBrief>(`/api/runs/${run.id}/review`, body),
    onSuccess: (r) => {
      localStorage.setItem(REVIEWER_KEY, name.trim())
      toast.success(`Invoice ${run.invoice_number ?? `run #${run.id}`}: ${DECISION_LABEL[r.final_decision as FinalDecision]}`)
      for (const k of ['review-queue', 'runs', 'stats', 'masters']) qc.invalidateQueries({ queryKey: [k] })
      qc.invalidateQueries({ queryKey: ['run', run.id] })
      onDone?.(r.final_decision as FinalDecision)
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const ready = note.trim().length > 0 && name.trim().length > 0 && !m.isPending
  const act = (action: string, extra: Record<string, unknown> = {}) =>
    m.mutate({ action, note: note.trim(), reviewer_name: name.trim(), ...extra })

  return (
    <div className={cn('space-y-2.5', compact && 'text-[13px]')}>
      <div className="grid gap-2 sm:grid-cols-[180px_1fr]">
        <input className={inputCls} placeholder="Your name" value={name} onChange={(e) => setName(e.target.value)} aria-label="Reviewer name" />
        <input
          className={inputCls}
          placeholder={awaitingVendor ? 'Note (e.g. what the vendor sent back)' : 'Note for the audit trail (required)'}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          aria-label="Review note"
        />
      </div>
      {bank && (
        <label className="flex cursor-pointer items-start gap-2 text-[12.5px] text-ink-2">
          <input type="checkbox" className="mt-0.5 accent-[#1d232b]" checked={verified} onChange={(e) => setVerified(e.target.checked)} />
          <span>I confirmed the bank change by phone with {String(bank.evidence.contact_name ?? 'the contact on file')} on {String(bank.evidence.contact_phone ?? 'the number on file')} — not a number from the invoice.</span>
        </label>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {suggestedPo && top?.rule_id === 'R-PO-05' ? (
          <Button variant="approve" size="sm" disabled={!ready} onClick={() => act('confirm_po', { confirmed_po: suggestedPo })}>
            <Check /> Confirm {suggestedPo} and approve
          </Button>
        ) : over?.evidence.approvable && Number(over.evidence.approvable) > 0 ? (
          <>
            <Button variant="approve" size="sm" disabled={!ready} onClick={() => act('approve', { approved_amount: over.evidence.approvable })}>
              <Check /> Approve {inr(over.evidence.approvable)} only
            </Button>
            <Button size="sm" disabled={!ready} onClick={() => act('approve')}>Approve full {inr(run.total)}</Button>
          </>
        ) : (
          <Button variant="approve" size="sm" disabled={!ready || (!!bank && !verified)} onClick={() => act('approve')}>
            {bank ? <ShieldAlert /> : <Check />} {bank ? 'Approve — change verified' : 'Approve'}
          </Button>
        )}
        {!awaitingVendor && (
          <Button size="sm" disabled={!ready} onClick={() => act('request_info')}>
            <MailQuestion /> Request info
          </Button>
        )}
        <Button variant="danger" size="sm" disabled={!ready} onClick={() => act('reject')}>
          <X /> Reject
        </Button>
        {!ready && !m.isPending && <span className="text-[11.5px] text-faint">Add your name and a note to decide.</span>}
      </div>
    </div>
  )
}
