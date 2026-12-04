import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, MODE, subscribe } from './api/client'
import { TopBar } from './components/TopBar'
import { GraphSheet } from './components/graph/GraphSheet'
import { Timeline } from './components/Timeline'
import { Compare } from './components/rail/Compare'
import { FixPanel } from './components/rail/FixPanel'
import { RiskGauge } from './components/rail/RiskGauge'
import { WhatIf } from './components/rail/WhatIf'
import { Results } from './components/Results'
import { Story } from './components/Story'
import { AnswerKey } from './components/rail/AnswerKey'
import { PLAYGROUND_SCENARIO, UPLOAD_SCENARIO, useApp } from './state/store'
import { YourData } from './components/YourData'

const queryClient = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } })

function useSession() {
  const { systemId, scenarioId, setSession, sessionId, setGraph, addTick, setRisk, setStreamStatus, graph: current } = useApp()
  const qc = useQueryClient()
  const epoch = useApp((s) => s.sessionEpoch)
  useEffect(() => {
    if (scenarioId === PLAYGROUND_SCENARIO || scenarioId === UPLOAD_SCENARIO) return   // created by the playground or upload call
    let cancelled = false
    api.startSession(systemId, scenarioId).then((id) => { if (!cancelled) setSession(id) })
    return () => { cancelled = true }
  }, [systemId, scenarioId, setSession, epoch])
  useEffect(() => {
    // the server keeps a few sessions and closes the least recently used: start a fresh one instead of a dead screen
    const lost = async () => {
      const s = useApp.getState()
      const note = (text: string) => {
        useApp.setState({ lostNote: text })
        setTimeout(() => useApp.setState({ lostNote: null }), 12000)
      }
      // the server keeps a few sessions (and may have restarted): rebuild the same system where it can
      try {
        if (s.scenarioId === UPLOAD_SCENARIO && s.uploaded) {
          const sid = await api.startSession(s.systemId, UPLOAD_SCENARIO)   // from the stored upload
          s.enterUpload(s.systemId, sid, s.uploaded)
          note('Your session had been closed; it was rebuilt from your stored data.')
          return
        }
        if (s.scenarioId === PLAYGROUND_SCENARIO && s.playground) {
          const p = await api.playground(s.playground.seed, s.playground.nVariables)   // same seed, same system
          s.enterPlayground(p.system_id, p.session_id, p.seed, p.n_variables)
          note('Your session had been closed; the same invented system was rebuilt from its seed.')
          return
        }
      } catch { /* fall through to a fresh demo session */ }
      const custom = s.scenarioId === PLAYGROUND_SCENARIO || s.scenarioId === UPLOAD_SCENARIO
      s.resetLive()
      useApp.setState({
        graph: null, job: null, sessionId: null, sessionEpoch: s.sessionEpoch + 1,
        ...(custom ? { scenarioId: 'payment_slowdown_dinner', systemId: 'cloud_checkout', playground: null, uploaded: null } : {}),
      })
      note(custom
        ? 'The server closed your invented or uploaded system and could not rebuild it. Back to the demo.'
        : 'The server closed this session to make room for other visitors, so a fresh one has started.')
    }
    const onLost = () => { void lost() }
    window.addEventListener('causaltwin:session-lost', onLost)
    return () => window.removeEventListener('causaltwin:session-lost', onLost)
  }, [])
  useEffect(() => {
    if (!sessionId) return
    return subscribe(sessionId, (e) => {
      if (e.event === 'tick') addTick(e.data)
      else if (e.event === 'risk') setRisk(e.data)
      else if (e.event === 'graph') setGraph(e.data)
      else if (e.event === 'job') {
        useApp.setState({ job: { status: e.data.status, message: e.data.message, progress: e.data.progress } })
        if (e.data.status === 'done') qc.invalidateQueries({ queryKey: ['graph', sessionId] })
      }
    }, setStreamStatus)
  }, [sessionId, addTick, setRisk, setGraph, setStreamStatus, qc])
  // live: the stream delivers the graph when it is ready (and on connect), and says when learning is done; only then
  // ask for it, so the browser never logs "not ready" answers. Recorded: ask straight away.
  const job = useApp((st) => st.job)
  const graph = useQuery({
    queryKey: ['graph', sessionId], queryFn: () => api.graph(sessionId!),
    enabled: !!sessionId && (MODE === 'fixtures' || job?.status === 'done') && !current,
    retry: (n, err) => (err as { status?: number }).status === 409 && n < 5, retryDelay: 3000,
  })
  useEffect(() => { if (graph.data) setGraph(graph.data) }, [graph.data, setGraph])
}

function LostNote() {
  const note = useApp((s) => s.lostNote)
  if (!note) return null
  return (
    <p role="status" className="absolute top-2 left-1/2 z-20 -translate-x-1/2 border border-ink bg-sheet px-3 py-1.5 text-sm">
      {note}
    </p>
  )
}

function Shell() {
  useSession()
  const view = useApp((s) => s.view)
  if (view === 'results' || view === 'data') {
    return (
      <div className="grid h-full grid-rows-[auto_1fr]">
        <TopBar />
        {view === 'results' ? <Results /> : <YourData />}
      </div>
    )
  }

  return (
    <div className="grid h-full grid-rows-[auto_1fr_auto]">
      <a href="#graph" className="skip-link">Skip to the causal graph</a>
      <TopBar />
      <main className="relative grid min-h-0 grid-cols-[1fr_380px]">
        <LostNote />
        <GraphSheet />
        <Story />
        <aside aria-label="Instruments" className="mx-4 mt-4 flex min-h-0 flex-col overflow-y-auto pr-1">
          <RiskGauge />
          <AnswerKey />
          <FixPanel />
          <Compare />
          <WhatIf />
        </aside>
      </main>
      <Timeline />
    </div>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Shell />
    </QueryClientProvider>
  )
}
