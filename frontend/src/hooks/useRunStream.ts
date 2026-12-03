import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, authedUrl } from '../lib/api'
import type { RunDetail, Step } from '../lib/types'

/** Run detail + live stage updates over SSE. A refresh mid-run rehydrates: the server replays persisted steps. */
export function useRunStream(id: number) {
  const qc = useQueryClient()
  const key = ['run', id]
  const query = useQuery({ queryKey: key, queryFn: () => api<RunDetail>(`/api/runs/${id}`), enabled: Number.isFinite(id) })
  const [connected, setConnected] = useState(false)
  const status = query.data?.status
  const done = status === 'completed' || status === 'failed'

  useEffect(() => {
    if (!Number.isFinite(id) || done || !query.data) return
    const es = new EventSource(authedUrl(`/api/runs/${id}/events`))
    const mergeSteps = (steps: Step[]) =>
      qc.setQueryData<RunDetail>(key, (old) => {
        if (!old) return old
        const byStage = new Map(steps.map((s) => [s.stage, s]))
        return { ...old, steps: old.steps.map((s) => (byStage.has(s.stage) ? { ...s, ...byStage.get(s.stage)!, output: s.output } : s)) }
      })
    es.onopen = () => setConnected(true)
    es.addEventListener('snapshot', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      qc.setQueryData<RunDetail>(key, (old) => (old ? { ...old, ...d.run } : old))
      mergeSteps(d.steps)
    })
    es.addEventListener('run_started', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      qc.setQueryData<RunDetail>(key, (old) => (old ? { ...old, ...d.run } : old))
    })
    const onStep = (e: Event) => {
      const d = JSON.parse((e as MessageEvent).data)
      mergeSteps([d.step])
      if (d.step.status !== 'running') qc.invalidateQueries({ queryKey: key })
    }
    es.addEventListener('step_started', onStep)
    es.addEventListener('step_completed', onStep)
    es.addEventListener('step_failed', onStep)
    es.addEventListener('run_completed', () => {
      qc.invalidateQueries({ queryKey: key })
      es.close()
      setConnected(false)
    })
    es.onerror = () => {
      setConnected(false)
      // let the browser retry; if the run already finished, a refetch settles the state
      qc.invalidateQueries({ queryKey: key })
    }
    return () => {
      es.close()
      setConnected(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, done, !!query.data])

  return { ...query, live: connected }
}
