import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api } from '../api/client'
import { clockTime } from '../lib/format'
import { useApp } from '../state/store'

/** Thin traces of the signals that matter, with event marks and the verified "prevented" moment. */
export function Timeline() {
  const { ticks, graph, verify, systemId } = useApp()
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  // what to draw comes from the spec: what you cannot control, then the failure metrics with their limits
  const TRACES = useMemo(() => {
    if (!spec.data) return []
    const exo = spec.data.variables.filter((v) => v.role === 'exogenous').map((v) => ({ id: v.id, label: v.label, threshold: undefined as number | undefined }))
    const fail = spec.data.failure.any_of.map((c) => ({ id: c.var, label: spec.data!.variables.find((v) => v.id === c.var)?.label ?? c.var, threshold: c.value }))
    return [...exo, ...fail].slice(0, 4)
  }, [spec.data])
  const W = 1000, rowH = 26
  const n = ticks.length
  const x = (i: number) => (n > 1 ? (i / (n - 1)) * W : 0)
  const label = (id: string) => graph?.nodes.find((nd) => nd.id === id)?.label ?? id
  const events = useMemo(() => ticks.flatMap((t, i) => t.events.map((e) => ({ i, e }))), [ticks])
  const prevented = verify.causal?.prevented
  return (
    <footer aria-label="Timeline" className="border-t border-rule px-5 pt-2 pb-3">
      {!n && <p className="text-sm text-ink-2">Waiting for live data.</p>}
      {n > 0 && (
        <div className="grid grid-cols-[120px_1fr] items-center gap-x-3">
          {TRACES.map((tr) => {
            const vals = ticks.map((t) => t.values[tr.id] ?? 0)
            const max = Math.max(...vals, (tr.threshold ?? 0) * 1.1, 1e-9)
            const y = (v: number) => rowH - 2 - (v / max) * (rowH - 4)
            return (
              <div key={tr.id} className="contents">
                <span className="text-xs text-ink-2">{tr.label}</span>
                <svg viewBox={`0 0 ${W} ${rowH}`} preserveAspectRatio="none" className="h-[26px] w-full" aria-hidden>
                  {tr.threshold && <line x1={0} x2={W} y1={y(tr.threshold)} y2={y(tr.threshold)} stroke="var(--color-risk)"
                    strokeWidth={1} strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />}
                  <polyline points={vals.map((v, i) => `${x(i)},${y(v)}`).join(' ')} fill="none"
                    stroke={tr.threshold && Math.max(...vals.slice(-5)) > tr.threshold ? 'var(--color-risk)' : 'var(--color-ink)'}
                    strokeWidth={1.25} vectorEffect="non-scaling-stroke" />
                </svg>
              </div>
            )
          })}
          <span className="text-xs text-ink-2">Events</span>
          <svg viewBox={`0 0 ${W} 18`} preserveAspectRatio="none" className="h-[18px] w-full" aria-label="Events">
            {events.map(({ i, e }) => (
              <g key={`${i}-${e}`}>
                <line x1={x(i)} x2={x(i)} y1={2} y2={16} stroke="var(--color-ink)" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
                <title>{label(e)} at {clockTime(ticks[i].time)}</title>
              </g>
            ))}
            {prevented && <line x1={W - 1} x2={W - 1} y1={0} y2={18} stroke="var(--color-ok)" strokeWidth={3} vectorEffect="non-scaling-stroke" />}
          </svg>
          <span />
          <div className="flex justify-between text-xs text-ink-2 num">
            <span>{clockTime(ticks[0].time)}</span>
            <span>{events.slice(-1).map(({ e }) => `Last event: ${label(e)}`)}</span>
            <span>{clockTime(ticks[n - 1].time)}</span>
          </div>
        </div>
      )}
    </footer>
  )
}
