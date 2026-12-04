import * as Slider from '@radix-ui/react-slider'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { WhatIfResult } from '../../api/models'
import { fmt, lc, pct, stepsAsTime } from '../../lib/format'
import { useApp } from '../../state/store'

function useDebounced<T>(value: T, ms: number) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

function BandChart({ w, variable, label, unit, threshold, timeStep }: { w: WhatIfResult; variable: string; label: string; unit: string; threshold: number; timeStep?: string }) {
  const b = w.forecasts[variable]
  if (!b) return null
  const W = 340, H = 110, pad = 26
  const max = Math.max(threshold * 1.15, ...b.p90)
  const x = (i: number) => pad + (i / (b.t.length - 1)) * (W - pad - 6)
  const y = (v: number) => H - 16 - (v / max) * (H - 26)
  const area = b.p90.map((v, i) => `${x(i)},${y(v)}`).join(' ') + ' ' + [...b.p10].reverse().map((v, i) => `${x(b.p10.length - 1 - i)},${y(v)}`).join(' ')
  return (
    <svg width="100%" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Forecast of ${label} with this change`}>
      <line x1={pad} x2={W - 6} y1={y(threshold)} y2={y(threshold)} stroke="var(--color-risk)" strokeWidth={1} strokeDasharray="3 3" />
      <text x={W - 6} y={y(threshold) - 4} textAnchor="end" fontSize={10} fill="var(--color-risk)">failure line {threshold} {unit}</text>
      <polygon points={area} fill="var(--color-act)" opacity={0.15} />
      <polyline points={b.p50.map((v, i) => `${x(i)},${y(v)}`).join(' ')} fill="none" stroke="var(--color-act)" strokeWidth={2} />
      <text x={pad} y={H - 2} fontSize={10} fill="var(--color-ink-2)">now</text>
      <text x={W - 6} y={H - 2} textAnchor="end" fontSize={10} fill="var(--color-ink-2)">+{stepsAsTime(b.t.length, timeStep)}</text>
      <text x={pad - 4} y={y(0) + 3} textAnchor="end" fontSize={10} fill="var(--color-ink-2)">0</text>
    </svg>
  )
}

/** What else the change moves, and what it leaves alone: downstream effects versus mere correlates. */
export function Downstream({ w, labels }: { w: WhatIfResult; labels: Map<string, { label: string; unit: string }> }) {
  const moved = (w.downstream ?? []).filter((d) => d.moved).slice(0, 4)
  const still = (w.downstream ?? []).filter((d) => !d.moved)
  const name = (v: string) => labels.get(v)?.label ?? v
  if (!moved.length && !still.length) return null
  return (
    <div className="mt-2 text-sm">
      {moved.length > 0 && (
        <p>
          <span className="text-ink-2">Further down the chain: </span>
          {moved.map((d, i) => (
            <span key={d.var} className="num">
              {i > 0 && '; '}{lc(name(d.var))} {fmt(d.before)} to {fmt(d.after)}
              {labels.get(d.var)?.unit && labels.get(d.var)!.unit !== 'ratio' ? ` ${labels.get(d.var)!.unit}` : ''}
            </span>
          ))}.
        </p>
      )}
      {still.length > 0 && (
        <p className="text-ink-2">
          Not affected, because nothing links them to this lever: {still.map((d) => lc(name(d.var))).join(', ')}.
        </p>
      )}
    </div>
  )
}

/** Drag a lever, see the forecast. Moving a slider marks that lever orange on the graph. */
export function WhatIf() {
  const { systemId, sessionId, ticks, pending, setPending, setEffects } = useApp()
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  const levers = useMemo(() => spec.data?.variables.filter((v) => v.role === 'controllable') ?? [], [spec.data])
  const latest = ticks[ticks.length - 1]
  const debounced = useDebounced(pending, 250)
  const active = Object.keys(debounced).length > 0
  const wi = useQuery({
    queryKey: ['whatif', sessionId, debounced],
    queryFn: () => api.whatIf(sessionId!, debounced),
    enabled: !!sessionId && active,
  })
  useEffect(() => {
    if (active && wi.data) setEffects({ source: 'whatif', items: wi.data.downstream ?? [] })
    else if (!active && useApp.getState().effects?.source === 'whatif') setEffects(null)
  }, [active, wi.data, setEffects])
  const labels = useMemo(() => new Map((spec.data?.variables ?? []).map((v) => [v.id, { label: v.label, unit: v.unit }])), [spec.data])
  const cond = spec.data?.failure.any_of[0]
  const condVar = spec.data?.variables.find((v) => v.id === cond?.var)
  return (
    <section aria-label="What if" className="border-t border-rule py-4">
      <div className="flex items-baseline justify-between">
        <h2 className="text-sm text-ink-2">What if you changed a lever</h2>
        {active && <button type="button" className="text-sm text-ink-2 underline underline-offset-2"
          onClick={() => levers.forEach((l) => setPending(l.id, null))}>Clear</button>}
      </div>
      <div className="mt-2 space-y-3">
        {levers.map((v) => {
          const [lo, hi] = v.bounds ?? [0, 1]
          const current = latest?.values[v.id] ?? lo
          const value = pending[v.id] ?? current
          const step = v.dtype === 'int' ? 1 : (hi - lo) / 100
          return (
            <div key={v.id}>
              <div className="flex justify-between text-sm">
                <label id={`lbl-${v.id}`}>{v.label}</label>
                <span className="num">
                  {pending[v.id] !== undefined ? <><span className="text-ink-2">{fmt(current)} to </span><span className="text-act-ink">{fmt(value)}</span></> : fmt(value)}
                  <span className="text-ink-2"> {v.unit}</span>
                </span>
              </div>
              <Slider.Root className="relative flex h-5 w-full touch-none items-center select-none" min={lo} max={hi} step={step}
                value={[value]} aria-labelledby={`lbl-${v.id}`}
                onValueChange={([x]) => setPending(v.id, x === current ? null : x)}>
                <Slider.Track className="relative h-[3px] grow bg-rule">
                  <Slider.Range className={`absolute h-full ${pending[v.id] !== undefined ? 'bg-act' : 'bg-ink-2'}`} />
                </Slider.Track>
                <Slider.Thumb className={`block size-3.5 border-2 bg-sheet ${pending[v.id] !== undefined ? 'border-act' : 'border-ink'}`}
                  aria-label={v.label} />
              </Slider.Root>
            </div>
          )
        })}
      </div>
      {active && (
        <div className="mt-3" aria-live="polite">
          {wi.isPending && <div className="h-[110px] animate-pulse bg-rule/40" aria-label="Forecasting" />}
          {wi.data && (
            <>
              <p className="num text-sm">Risk {pct(wi.data.risk_before)} <span className="text-ink-2">to</span> {pct(wi.data.risk_after)}</p>
              {cond && <BandChart w={wi.data} variable={cond.var} label={condVar?.label ?? cond.var} unit={condVar?.unit ?? ''} threshold={cond.value} timeStep={spec.data?.time_step} />}
              <Downstream w={wi.data} labels={labels} />
              {wi.data.extrapolation.length > 0 && (
                <p className="text-sm text-risk">Outside the data: {wi.data.extrapolation.map((e) => `${e.var} ${e.value} (seen ${e.observed_min}–${e.observed_max})`).join(', ')}.</p>
              )}
            </>
          )}
          {wi.isError && <p className="text-sm text-risk">{(wi.error as Error).message}</p>}
        </div>
      )}
    </section>
  )
}
