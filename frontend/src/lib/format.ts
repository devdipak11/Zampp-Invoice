import type { Decision, FinalDecision } from './types'

const inrFmt = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const inrShort = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

export function inr(v: string | number | null | undefined, opts: { whole?: boolean } = {}): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = typeof v === 'number' ? v : Number(v)
  if (!Number.isFinite(n)) return '—'
  return (opts.whole ? inrShort : inrFmt).format(n)
}

/** ₹12.4 L / ₹1.2 Cr for tiles. */
export function inrCompact(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`
  return inrShort.format(n)
}

export function ms(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  if (v < 1000) return `${v} ms`
  if (v < 60000) return `${(v / 1000).toFixed(1)} s`
  return `${Math.floor(v / 60000)}m ${Math.round((v % 60000) / 1000)}s`
}

export function when(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  const now = Date.now()
  const diff = (now - d.getTime()) / 1000
  if (diff < 45) return 'just now'
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`
  if (diff < 86400 && new Date(now).getDate() === d.getDate()) {
    return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function dateLong(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const DECISION_LABEL: Record<FinalDecision, string> = {
  AUTO_APPROVED: 'Auto-approved',
  APPROVED: 'Approved',
  NEEDS_REVIEW: 'Needs review',
  NEEDS_INFO: 'Needs info',
  REJECTED: 'Rejected',
}

export function decisionTone(d: FinalDecision | null | undefined): 'approved' | 'review' | 'info' | 'rejected' | 'none' {
  if (!d) return 'none'
  if (d === 'AUTO_APPROVED' || d === 'APPROVED') return 'approved'
  if (d === 'NEEDS_REVIEW') return 'review'
  if (d === 'NEEDS_INFO') return 'info'
  return 'rejected'
}

export const DECISION_ORDER: Decision[] = ['AUTO_APPROVED', 'NEEDS_REVIEW', 'NEEDS_INFO', 'REJECTED']

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(digits)}%`
}

export function sourceLabel(s: string | null | undefined): string {
  return ({ live: 'Live model call', cache: 'Cached extraction', cache_bootstrap: 'Cached reference extraction' } as Record<string, string>)[s ?? ''] ?? 'Not extracted'
}
