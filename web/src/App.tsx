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
  useEffect(() => {
    if (scenarioId === PLAYGROUND_SCENARIO || scenarioId === UPLOAD_SCENARIO) return   // created by the playground or upload call
    let cancelled = false
    api.startSession(systemId, scenarioId).then((id) => { if (!cancelled) setSession(id) })
    return () => { cancelled = true }
  }, [systemId, scenarioId, setSession])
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
