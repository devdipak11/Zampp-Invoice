import { AlertTriangle, Check, Loader2, Minus, X } from 'lucide-react'
import { cn } from '../../lib/cn'
import type { StepStatus } from '../../lib/types'

export function StepIcon({ status, className }: { status: StepStatus; className?: string }) {
  const base = 'flex size-[26px] shrink-0 items-center justify-center rounded-full border text-[11px] transition-colors'
  switch (status) {
    case 'running':
      return <span className={cn(base, 'border-ink bg-surface text-ink', className)}><Loader2 className="size-3.5 animate-spin" /></span>
    case 'passed':
      return <span className={cn(base, 'border-ink bg-ink text-paper', className)}><Check className="size-3.5" strokeWidth={2.6} /></span>
    case 'warned':
      return <span className={cn(base, 'border-review bg-review-soft text-review', className)}><AlertTriangle className="size-3.5" strokeWidth={2.2} /></span>
    case 'failed':
      return <span className={cn(base, 'border-rejected bg-rejected-soft text-rejected', className)}><X className="size-3.5" strokeWidth={2.6} /></span>
    case 'skipped':
      return <span className={cn(base, 'border-dashed border-line-strong bg-paper text-faint', className)}><Minus className="size-3.5" /></span>
    default:
      return <span className={cn(base, 'border-line-strong bg-surface', className)} />
  }
}
