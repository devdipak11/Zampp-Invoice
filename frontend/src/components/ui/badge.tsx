import { cn } from '../../lib/cn'
import { DECISION_LABEL, decisionTone } from '../../lib/format'
import type { FinalDecision } from '../../lib/types'

const TONE: Record<string, string> = {
  approved: 'bg-approved-soft text-approved',
  review: 'bg-review-soft text-review',
  info: 'bg-info-soft text-info',
  rejected: 'bg-rejected-soft text-rejected',
  none: 'bg-sunken text-muted',
}
const DOT: Record<string, string> = {
  approved: 'bg-approved',
  review: 'bg-review',
  info: 'bg-info',
  rejected: 'bg-rejected',
  none: 'bg-faint',
}

export function DecisionBadge({ decision, critical, className, size = 'md' }: {
  decision: FinalDecision | null | undefined
  critical?: boolean
  className?: string
  size?: 'sm' | 'md'
}) {
  const tone = decisionTone(decision)
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full font-medium whitespace-nowrap',
        size === 'sm' ? 'px-2 py-px text-[11.5px]' : 'px-2.5 py-0.5 text-[12px]',
        TONE[tone],
        className,
      )}
    >
      <span className={cn('size-1.5 rounded-full', DOT[tone])} />
      {decision ? DECISION_LABEL[decision] : 'Processing'}
      {critical && <span className="font-semibold uppercase tracking-wide text-[10px]">· critical</span>}
    </span>
  )
}

export function Tag({ children, className, mono }: { children: React.ReactNode; className?: string; mono?: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded border border-line bg-surface px-1.5 py-px text-[11.5px] text-ink-2 whitespace-nowrap',
        mono && 'font-mono text-[11px]',
        className,
      )}
    >
      {children}
    </span>
  )
}

export function decisionDot(decision: FinalDecision | null | undefined) {
  return DOT[decisionTone(decision)]
}
