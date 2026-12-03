import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, authedUrl } from '../lib/api'
import type { Health, Quota, RuleInfo, Scenario, Stats } from '../lib/types'

export function useRules() {
  return useQuery({
    queryKey: ['rules'],
    queryFn: () => api<{ items: RuleInfo[] }>('/api/rules'),
    staleTime: Infinity,
    select: (d) => Object.fromEntries(d.items.map((r) => [r.rule_id, r])) as Record<string, RuleInfo>,
  })
}

export function useScenarios() {
  return useQuery({ queryKey: ['scenarios'], queryFn: () => api<{ items: Scenario[] }>('/api/demo/scenarios'), staleTime: Infinity })
}

export function useStats() {
  return useQuery({ queryKey: ['stats'], queryFn: () => api<Stats>('/api/stats') })
}

export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: () => api<Health>('/api/health'), refetchInterval: 30000 })
}

export function useQuota() {
  return useQuery({ queryKey: ['quota'], queryFn: () => api<Quota>('/api/quota'), refetchInterval: 20000 })
}

export function useQueueCounts() {
  return useQuery({
    queryKey: ['review-queue'],
    queryFn: () => api<{ items: any[]; counts: { critical: number; review: number; awaiting_vendor: number } }>('/api/review-queue'),
  })
}

/** One app-wide SSE connection: refresh lists whenever any run starts, finishes or is reviewed. */
export function useLiveRefresh(enabled: boolean) {
  const qc = useQueryClient()
  useEffect(() => {
    if (!enabled) return
    let es: EventSource | null = null
    let retry: number | undefined
    let timer: number | undefined
    const refresh = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        for (const k of ['runs', 'stats', 'review-queue', 'masters', 'quota', 'batch']) qc.invalidateQueries({ queryKey: [k] })
      }, 150)
    }
    const connect = () => {
      es = new EventSource(authedUrl('/api/events'))
      for (const t of ['run_queued', 'run_started', 'run_completed', 'run_reviewed', 'demo_reset']) es.addEventListener(t, refresh)
      es.onerror = () => {
        es?.close()
        retry = window.setTimeout(connect, 4000)
      }
    }
    connect()
    return () => {
      es?.close()
      window.clearTimeout(retry)
      window.clearTimeout(timer)
    }
  }, [enabled, qc])
}
