import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, subscribe } from './api/client'
import { TopBar } from './components/TopBar'
import { GraphSheet } from './components/graph/GraphSheet'
import { Timeline } from './components/Timeline'
import { Compare } from './components/rail/Compare'
import { FixPanel } from './components/rail/FixPanel'
import { RiskGauge } from './components/rail/RiskGauge'
import { WhatIf } from './components/rail/WhatIf'
import { Results } from './components/Results'
import { Story } from './components/Story'
import { useApp } from './state/store'

const queryClient = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } })

function useSession() {
  const { systemId, scenarioId, setSession, sessionId, setGraph, addTick, setRisk, setStreamStatus } = useApp()
  useEffect(() => {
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
    }, setStreamStatus)
  }, [sessionId, addTick, setRisk, setGraph, setStreamStatus])
  const graph = useQuery({ queryKey: ['graph', sessionId], queryFn: () => api.graph(sessionId!), enabled: !!sessionId })
  useEffect(() => { if (graph.data) setGraph(graph.data) }, [graph.data, setGraph])
}

function Shell() {
  useSession()
  const view = useApp((s) => s.view)
  if (view === 'results') {
    return (
      <div className="grid h-full grid-rows-[auto_1fr]">
        <TopBar />
        <Results />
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
