import { useRules } from '../hooks/queries'
import { cn } from '../lib/cn'
import { Tip } from './ui/tooltip'

export function RuleChip({ id, tone = 'neutral', className }: { id: string; tone?: 'neutral' | 'fail' | 'warn'; className?: string }) {
  const rules = useRules()
  const r = rules.data?.[id]
  return (
    <Tip
      content={
        r ? (
          <div>
            <div className="font-mono text-[11px] text-paper/70">{id}</div>
            <div className="font-medium">{r.title}</div>
            <div className="mt-1 text-paper/85">{r.checks}</div>
            <div className="mt-1.5 text-paper/70">Why it matters: {r.why}</div>
          </div>
        ) : id
      }
    >
      <span
        tabIndex={0}
        className={cn(
          'inline-flex cursor-help items-center gap-1.5 rounded border bg-surface px-1.5 py-0.5 text-[12px] text-ink-2',
          tone === 'fail' ? 'border-ink/25' : 'border-line',
          className,
        )}
      >
        <span className="font-mono text-[10.5px] text-muted">{id}</span>
        {r && <span>{r.short}</span>}
      </span>
    </Tip>
  )
}
