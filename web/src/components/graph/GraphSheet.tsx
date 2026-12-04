import { Background, BackgroundVariant, ReactFlow, ReactFlowProvider, type Edge as RFEdge, type Node as RFNode, type NodeChangeset } from '@xyflow/react'
import '@xyflow/react/dist/base.css'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { CausalGraph } from '../../api/models'
import { clockTime, pct, stepsAsTime } from '../../lib/format'
import { useApp } from '../../state/store'
import { SvgDefs, type LinkData, type Pulse } from './edges'
import { IncidentBanner } from '../IncidentBanner'
import { edgeTypes, nodeTypes } from './types'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { ancestorsOf, layoutGraph, pathEdges } from './layout'
import type { BubbleData } from './nodes'

function TitleBlock({ g, timeStep }: { g: CausalGraph; timeStep?: string }) {
  const nBoot = Math.max(0, ...g.edges.map((e) => e.n_boot))
  const rows: [string, string][] = [
    ['Revision', String(g.rev)],
    ['Data', `${stepsAsTime(g.data_window.n_steps, timeStep)} to ${clockTime(g.data_window.end)}`],
    ['Re-tests', nBoot ? `${nBoot} resamples` : 'not yet'],
    ['Stability', nBoot ? pct(g.overall_stability) : '–'],
    ['Last change', g.change_note && g.change_note !== 'No cause links changed.' ? g.change_note : g.trigger],
  ]
  return (
    <dl className="absolute right-3 bottom-3 z-10 hidden grid-cols-[auto_auto] border border-ink bg-sheet text-xs min-[1200px]:grid" aria-label="Graph details">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="border-b border-r border-rule px-2 py-0.5 text-ink-2">{k}</dt>
          <dd className="num m-0 max-w-[280px] border-b border-rule px-2 py-0.5">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

function Legend({ kinds }: { kinds: Set<string> }) {
  const item = (svg: React.ReactNode, text: string) => (
    <span className="flex items-center gap-1.5">{svg}<span>{text}</span></span>
  )
  const line = (color: string, dash?: string) => (
    <svg width={26} height={8} aria-hidden><line x1={0} x2={26} y1={4} y2={4} stroke={color} strokeWidth={2} strokeDasharray={dash} /></svg>
  )
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-2">
      {item(line('var(--color-cause)'), 'Causes')}
      {item(line('var(--color-corr)', '4 3'), 'Only correlated')}
      {kinds.has('undirected') && item(line('var(--color-ink-2)'), 'Linked, direction unknown (or a shared hidden cause)')}
      {kinds.has('hidden_confounder') && item(line('var(--color-ink-2)', '1 3'), 'Unexplained link: hidden cause or missed link')}
      {kinds.has('confirmed') && item(<span className="grid size-[14px] place-items-center rounded-full border border-ok bg-sheet text-[9px] leading-none text-ok" aria-hidden>✓</span>, 'Confirmed by past changes to a lever')}
      {item(<svg width={14} height={14} aria-hidden><circle cx={7} cy={7} r={6} fill="var(--color-sheet)" stroke="var(--color-ink)" /><line x1={1} x2={13} y1={7} y2={7} stroke="var(--color-ink)" /></svg>, 'You can change it')}
      {item(<svg width={14} height={14} aria-hidden><circle cx={7} cy={7} r={6} fill="none" stroke="var(--color-ink)" /><circle cx={7} cy={7} r={4} fill="none" stroke="var(--color-ink)" /></svg>, 'Outside your control')}
    </div>
  )
}

function Sheet() {
  const { graph, ticks, risk, selectedNode, select, pending, playing, playStart, rec, baseline, setPlaying, job, systemId, effects } = useApp()
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  const [showCorr, setShowCorr] = useState(true)
  const [showWeak, setShowWeak] = useState(false)
  const [layout, setLayout] = useState<Awaited<ReturnType<typeof layoutGraph>> | null>(null)
  const prevPos = useRef<Map<string, { x: number; y: number }> | undefined>(undefined)
  // React Flow measures each node once and shows it only when measured; nodes here are rebuilt from live data every
  // tick, so keep the measurements and hand them back, or rebuilt nodes stay hidden
  const [measured, setMeasured] = useState<Record<string, { width: number; height: number }>>({})
  const onNodesChange = useCallback((changes: NodeChangeset<RFNode>) => {
    const dims = changes.getByType('dimensions').filter((c) => c.dimensions)
    if (!dims.length) return
    setMeasured((m) => {
      const next = { ...m }
      for (const c of dims) next[c.id] = c.dimensions!
      return next
    })
  }, [])

  useEffect(() => {
    if (!graph) return
    let alive = true
    layoutGraph(graph, prevPos.current).then((l) => {
      if (!alive) return
      prevPos.current = l.pos
      setLayout(l)
    })
    return () => { alive = false }
  }, [graph])

  const latest = ticks[ticks.length - 1]
  const recentEvents = useMemo(() => new Set(ticks.slice(-10).flatMap((t) => t.events)), [ticks])
  const focus = useMemo(() => {
    if (!graph || !selectedNode) return null
    const path = pathEdges(graph, selectedNode)
    const nodes = new Set([selectedNode, 'failure'])
    for (const e of graph.edges) if (path.has(e.id)) { nodes.add(e.source); nodes.add(e.target) }
    if (!path.size) for (const a of ancestorsOf(graph, selectedNode)) nodes.add(a)
    return { path, nodes }
  }, [graph, selectedNode])
  const acting = useMemo(() => new Set(Object.keys(pending)), [pending])
  // ---- the signature moment: schedule the pulse along the chosen path --------------------------------
  const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  const schedule = useMemo(() => {
    const out = new Map<string, Pulse>()
    if (!graph || !playing) return { pulses: out, total: 0, path: new Set<string>(), lever: null as string | null }
    const MS_PER_MIN = reduced ? 175 : 350, HOP = reduced ? 300 : 520
    const start = playStart
    if (playing === 'causal' && rec?.options[0]) {
      const ids = rec.options[0].path_edge_ids
      let t = 120
      for (const id of ids) {
        const e = graph.edges.find((x) => x.id === id)
        if (!e) continue
        t += e.lag * MS_PER_MIN
        out.set(id, { start, delay: t, duration: HOP, reduced })
        t += HOP
      }
      return { pulses: out, total: t + 300, path: new Set(ids), lever: Object.keys(rec.options[0].changes)[0] }
    }
    if (playing === 'baseline' && baseline) {
      const lever = Object.keys(baseline.naive_fix.changes)[0]
      const corr = graph.edges.filter((e) => e.kind === 'correlation_only' && (e.source === lever || e.target === lever))
        .sort((a, b) => Math.abs(b.strength) - Math.abs(a.strength))[0]
      if (corr) out.set(corr.id, { start, delay: 120, duration: 900, stopAt: 0.5, reduced })
      return { pulses: out, total: 120 + 900 + 700, path: new Set(corr ? [corr.id] : []), lever }
    }
    return { pulses: out, total: 0, path: new Set<string>(), lever: null }
  }, [graph, playing, playStart, rec, baseline, reduced])
  useEffect(() => {
    if (!playing) return
    const t = setTimeout(() => setPlaying(null), Math.max(schedule.total, 600))
    return () => clearTimeout(t)
  }, [playing, schedule.total, setPlaying])

  const recPath = useMemo(() => new Set(rec?.options[0]?.path_edge_ids ?? []), [rec])
  // links new in this revision glow briefly (not on the first graph, where everything is new)
  const added = useMemo(() => new Set(graph && graph.rev > 1 ? graph.added ?? [] : []), [graph])
  // label only the strongest look-alike by default; more appear when a node is selected
  const topCorr = useMemo(() => graph?.edges.filter((e) => e.kind === 'correlation_only')
    .sort((a, b) => Math.abs(b.strength) - Math.abs(a.strength))[0]?.id, [graph])

  const shifts = useMemo(() => new Map((effects?.items ?? []).map((d) => [d.var, d])), [effects])

  const nodes: RFNode[] = useMemo(() => {
    if (!graph || !layout) return []
    return graph.nodes.filter((n) => layout.visible.has(n.id)).map((n) => {
      const value = n.role === 'event' ? (recentEvents.has(n.id) ? 1 : 0) : latest?.values[n.id]
      const data: BubbleData = {
        label: n.label, role: n.role, unit: n.unit, value,
        dim: focus ? !focus.nodes.has(n.id) : false,
        emphasis: acting.has(n.id) || schedule.lever === n.id ? 'act'
          : focus?.nodes.has(n.id) && n.id !== 'failure' ? 'path' : null,
        riskLevel: n.role === 'failure' ? risk?.risk ?? 0 : undefined,
        shift: playing ? undefined : shifts.get(n.id),
      }
      return {
        id: n.id, position: layout.pos.get(n.id) ?? { x: 0, y: 0 }, data,
        type: n.role === 'event' ? 'event' : n.role === 'failure' ? 'failure' : 'bubble',
        ariaLabel: `${n.label}${value !== undefined && n.role !== 'event' ? `: ${value}` : ''}${data.shift
          ? data.shift.moved ? `, forecast ${data.shift.after} with the change` : ', not affected by the change' : ''}`,
        draggable: false,
        measured: measured[n.id],
      }
    })
  }, [graph, layout, latest, recentEvents, focus, acting, risk, schedule.lever, measured, shifts, playing])

  const edges: RFEdge[] = useMemo(() => {
    if (!graph || !layout) return []
    return graph.edges
      .filter((e) => layout.visible.has(e.source) && layout.visible.has(e.target) && e.source !== e.target)
      .filter((e) => showCorr || e.kind !== 'correlation_only')
      // weak links (tiny effects, or not confirmed by re-tests) are hidden unless asked for or on a fix's path
      .filter((e) => showWeak || e.kind !== 'causal' || e.origin !== 'discovered' || recPath.has(e.id)
        || (Math.abs(e.strength) >= 0.1 && (e.n_boot === 0 || e.stability >= 0.5)))
      .map((e) => {
        const onPath = focus?.path.has(e.id) ?? false
        const fresh = added.has(e.id) && e.kind !== 'correlation_only'
        const data: LinkData = {
          kind: e.kind, lag: e.lag, strength: e.strength, stability: e.stability, nBoot: e.n_boot, origin: e.origin,
          dim: playing ? !schedule.path.has(e.id) && e.kind !== 'causal' : focus ? !onPath : false,
          emphasis: onPath && acting.has(e.source) ? 'act' : onPath ? 'path' : null,
          pulse: schedule.pulses.get(e.id),
          fresh,
          tests: e.tests ?? undefined,
          showLabel: onPath || (!focus && e.id === topCorr) || (!focus && e.origin === 'recent')
            || (!!focus && (e.kind === 'correlation_only' || e.kind === 'hidden_confounder') && (e.source === selectedNode || e.target === selectedNode)),
          points: layout.routes.get(e.id),
          timeStep: spec.data?.time_step,
        }
        return { id: e.id, source: e.source, target: e.target, type: 'link', data, focusable: false }
      })
  }, [graph, layout, showCorr, showWeak, recPath, focus, acting, topCorr, selectedNode, schedule, playing, spec.data, added])

  return (
    <section id="graph" aria-label="Causal graph" className="relative m-4 mr-0 flex min-h-0 flex-col border border-rule bg-sheet">
      <div className="flex items-center gap-4 border-b border-rule px-4 py-2">
        <div>
          <h2 className="text-base font-medium">What causes failure</h2>
          <IncidentBanner />
        </div>
        <Legend kinds={new Set([...(graph?.edges.map((e) => e.kind) ?? []), ...(graph?.edges.some((e) => e.tests?.verdict === 'confirmed') ? ['confirmed'] : [])])} />
        <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-ink-2">
          <input type="checkbox" checked={showCorr} onChange={(e) => setShowCorr(e.target.checked)} className="accent-[var(--color-cause)]" />
          Show correlations
        </label>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-ink-2">
          <input type="checkbox" checked={showWeak} onChange={(e) => setShowWeak(e.target.checked)} className="accent-[var(--color-cause)]" />
          Show weak links
        </label>
      </div>
      <div className="relative min-h-0 flex-1">
        <SvgDefs />
        {!graph && (
          <div className="p-6 text-ink-2" role="status" aria-live="polite">
            <p>Learning what causes what from the history.</p>
            {job && job.status !== 'done' && (
              <>
                <p className="mt-1 text-sm">{job.message}</p>
                <div className="mt-2 h-[3px] w-64 bg-rule"><div className="h-full bg-ink" style={{ width: `${Math.max(5, job.progress * 100)}%`, transition: 'width 400ms' }} /></div>
              </>
            )}
            {job?.status === 'failed' && <p className="mt-1 text-sm text-risk">Learning failed: {job.message}</p>}
          </div>
        )}
        {graph && layout && (   // mount once the layout exists, so the first fit sees the real nodes
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} onNodesChange={onNodesChange}
            fitView fitViewOptions={{ padding: { top: 0.06, left: 0.16, bottom: 0.1, right: 0.09 } }} minZoom={0.4} maxZoom={1.6}
            nodesConnectable={false} elementsSelectable
            onNodeClick={(_, n) => select(selectedNode === n.id ? null : n.id)}
            onPaneClick={() => select(null)}
            onKeyDown={(ev) => { if (ev.key === 'Escape') select(null) }}>
            <Background variant={BackgroundVariant.Lines} gap={24} color="var(--color-grid)" />
          </ReactFlow>
        )}
        {graph && <TitleBlock g={graph} timeStep={spec.data?.time_step} />}
      </div>
    </section>
  )
}

export function GraphSheet() {
  return (
    <ReactFlowProvider>
      <Sheet />
    </ReactFlowProvider>
  )
}
