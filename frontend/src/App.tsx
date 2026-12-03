import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { Database, FileUp, Inbox, LayoutGrid, Lock, SlidersHorizontal, Workflow } from 'lucide-react'
import { Component, useEffect, useState, type ReactNode } from 'react'
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Toaster } from 'sonner'
import { Button } from './components/ui/button'
import { inputCls } from './components/ui/misc'
import { TooltipProvider } from './components/ui/tooltip'
import { useHealth, useLiveRefresh, useQueueCounts } from './hooks/queries'
import { api, ApiError, getPasscode, onUnauthorized, setPasscode } from './lib/api'
import { cn } from './lib/cn'
import AboutPage from './pages/About'
import BatchPage from './pages/Batch'
import DashboardPage from './pages/Dashboard'
import DataPage from './pages/Data'
import PolicyPage from './pages/Policy'
import ProcessPage from './pages/Process'
import ReviewPage from './pages/Review'
import RunPage from './pages/Run'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      refetchOnWindowFocus: false,
      retry: (n, err) => !(err instanceof ApiError && [401, 404].includes(err.status)) && n < 2,
    },
  },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <BrowserRouter>
          <Gate>
            <Shell>
              <Routes>
                <Route path="/" element={<DashboardPage />} />
                <Route path="/new" element={<ProcessPage />} />
                <Route path="/runs/:id" element={<RunPage />} />
                <Route path="/batch" element={<BatchPage />} />
                <Route path="/review" element={<ReviewPage />} />
                <Route path="/data" element={<DataPage />} />
                <Route path="/policy" element={<PolicyPage />} />
                <Route path="/about" element={<AboutPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Shell>
          </Gate>
        </BrowserRouter>
        <Toaster position="bottom-right" toastOptions={{ className: 'font-sans text-[13px]' }} />
      </TooltipProvider>
    </QueryClientProvider>
  )
}

/** Simple access gate: asks for the passcode once, stores it locally, sends it as X-Passcode. */
function Gate({ children }: { children: ReactNode }) {
  const health = useQuery({ queryKey: ['health'], queryFn: () => api<{ passcode_required: boolean }>('/api/health') })
  const [ok, setOk] = useState<boolean | null>(null)
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const off = onUnauthorized(() => setOk(false))
    return off
  }, [])
  useEffect(() => {
    if (!health.data) return
    if (!health.data.passcode_required) return setOk(true)
    if (!getPasscode()) return setOk(false)
    api('/api/auth/check').then(() => setOk(true)).catch(() => setOk(false))
  }, [health.data])

  if (health.isError) {
    return (
      <Centered>
        <p className="text-[14px] font-medium">The service is starting up or unreachable.</p>
        <p className="mt-1 text-[13px] text-muted">A sleeping free instance can take up to a minute to wake. This page retries automatically.</p>
        <Retry onRetry={() => health.refetch()} />
      </Centered>
    )
  }
  if (ok === null) return <Centered><p className="text-[13px] text-muted">Loading…</p></Centered>
  if (ok) return <>{children}</>

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setPasscode(value.trim())
    try {
      await api('/api/auth/check')
      setOk(true)
      queryClient.invalidateQueries()
    } catch {
      setPasscode('')
      setError('That passcode is not right.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Centered>
      <form onSubmit={submit} className="w-full max-w-xs">
        <div className="mb-5 flex items-center gap-2.5">
          <Wordmark />
        </div>
        <div className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium"><Lock className="size-3.5" /> Enter the access passcode</div>
        <p className="mb-3 text-[12.5px] text-muted">It was shared with the link. You only need to enter it once on this browser.</p>
        <input autoFocus type="password" className={inputCls} value={value} onChange={(e) => setValue(e.target.value)} placeholder="Passcode" />
        {error && <p className="mt-2 text-[12.5px] text-rejected">{error}</p>}
        <Button variant="primary" className="mt-3 w-full" disabled={!value || busy} type="submit">Continue</Button>
      </form>
    </Centered>
  )
}

function Retry({ onRetry }: { onRetry: () => void }) {
  useEffect(() => {
    const t = window.setInterval(onRetry, 5000)
    return () => window.clearInterval(t)
  }, [onRetry])
  return <Button className="mt-4" onClick={onRetry}>Try again</Button>
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen flex-col items-center justify-center px-6 text-center [&>form]:text-left">{children}</div>
}

function Wordmark({ compact }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#1d232b" />
        <path d="M8 11h16M8 16h16M8 21h9" stroke="#f6f5f1" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="22.5" cy="21" r="2.6" fill="#d9a441" />
      </svg>
      {!compact && (
        <div className="leading-none">
          <div className="font-serif text-[17px] font-medium tracking-tight text-ink">Matchbook</div>
          <div className="mt-0.5 text-[10.5px] font-medium uppercase tracking-[0.14em] text-muted">Accounts payable</div>
        </div>
      )}
    </div>
  )
}

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutGrid, end: true },
  { to: '/new', label: 'Process invoice', icon: FileUp },
  { to: '/review', label: 'Review queue', icon: Inbox, badge: true },
  { to: '/data', label: 'Reference data', icon: Database },
  { to: '/policy', label: 'Policy', icon: SlidersHorizontal },
  { to: '/about', label: 'How it works', icon: Workflow },
]

function Shell({ children }: { children: ReactNode }) {
  useLiveRefresh(true)
  const queue = useQueueCounts()
  const health = useHealth()
  const loc = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0) // newer browsers return a Promise here; never return it from an effect
  }, [loc.pathname])
  const reviewCount = queue.data?.counts.review ?? 0
  const critical = queue.data?.counts.critical ?? 0
  return (
    <div className="min-h-screen lg:pl-[220px]">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[220px] flex-col border-r border-line bg-paper lg:flex">
        <div className="px-5 pb-6 pt-5"><Wordmark /></div>
        <nav className="flex flex-col gap-0.5 px-3">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.end}
              className={({ isActive }) =>
                cn(
                  'group relative flex items-center gap-2.5 rounded-md px-2.5 py-[7px] text-[13.5px] text-ink-2 transition-colors hover:bg-sunken hover:text-ink',
                  isActive && 'bg-surface text-ink font-medium shadow-[0_0_0_1px_var(--color-line)]',
                )
              }
            >
              <n.icon className="size-4 text-muted group-hover:text-ink" strokeWidth={1.8} />
              {n.label}
              {n.badge && reviewCount > 0 && (
                <span className={cn('ml-auto rounded-full px-1.5 text-[11px] font-semibold num', critical ? 'bg-rejected-soft text-rejected' : 'bg-review-soft text-review')}>
                  {reviewCount}
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto border-t border-line px-5 py-4 text-[11.5px] leading-relaxed text-muted">
          <div className="flex items-center gap-1.5">
            <span className={cn('size-1.5 rounded-full', health.data?.status === 'ok' ? 'bg-approved' : 'bg-review')} />
            {health.data?.status === 'ok' ? 'All systems normal' : 'Checking…'}
          </div>
          <div>Reading: {health.data?.llm_configured ? 'language model + cache' : 'cache only (no model key)'}</div>
          <div>Store: {health.data?.database ?? '—'}</div>
        </div>
      </aside>
      {/* compact top bar for narrow screens */}
      <header className="sticky top-0 z-30 flex items-center gap-3 overflow-x-auto border-b border-line bg-paper/95 px-4 py-2.5 backdrop-blur lg:hidden">
        <Wordmark compact />
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => cn('whitespace-nowrap rounded px-2 py-1 text-[13px] text-ink-2', isActive && 'bg-surface font-medium text-ink')}>
            {n.label}
          </NavLink>
        ))}
      </header>
      <main className="mx-auto max-w-[1360px] px-5 py-7 lg:px-9">
        <ErrorBoundary key={loc.pathname}>{children}</ErrorBoundary>
      </main>
    </div>
  )
}

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) {
    return { error }
  }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
        <p className="text-[14px] font-medium">This page hit a problem.</p>
        <p className="mt-1 text-[13px] text-muted">{this.state.error.message}</p>
        <Button className="mt-4" onClick={() => window.location.reload()}>Reload</Button>
      </div>
    )
  }
}
