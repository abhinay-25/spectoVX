import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api } from '../api/client'
import { clockTime, fmt } from '../lib/format'
import { useApp } from '../state/store'

/** One line that says what is happening right now, computed from the spec's failure rule and the live data. */
export function IncidentBanner() {
  const { ticks, systemId, verify, heldRisk } = useApp()
  const held = heldRisk !== null
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  const state = useMemo(() => {
    if (!spec.data || !ticks.length) return null
    const conds = spec.data.failure.any_of
    const breach = (t: (typeof ticks)[number]) => conds.find((c) => {
      const v = t.values[c.var]
      return v !== undefined && (c.op.startsWith('>') ? v > c.value : v < c.value)
    })
    const last = ticks[ticks.length - 1]
    const now = breach(last)
    if (!now) return { failing: false, last }
    // walk back to where it started, ignoring dips back under the limit shorter than 3 minutes
    let i = ticks.length - 1
    while (i > 0 && [1, 2, 3].some((k) => i - k >= 0 && breach(ticks[i - k]))) i--
    while (i < ticks.length - 1 && !breach(ticks[i])) i++
    const v = spec.data.variables.find((x) => x.id === now.var)
    return { failing: true, since: ticks[i].time, label: v?.label ?? now.var, value: last.values[now.var], limit: now.value, unit: v?.unit ?? '', last }
  }, [spec.data, ticks])
  if (!state || !spec.data) return null
  const what = spec.data.failure.label
  if (held && verify.causal?.prevented) {   // recorded mode: the replay cannot react, so say what the simulator showed
    return (
      <p className="num text-sm" role="status">
        <span className="text-ok">Fix applied.</span>
        <span className="text-ink-2"> These readings are the original recording; in the simulator the fix cut the next hour
          from {verify.causal.failure_steps_before} to {verify.causal.failure_steps_after} failing minutes.</span>
      </p>
    )
  }
  if (!state.failing) {
    return (
      <p className="num text-sm text-ink-2" role="status">
        {verify.causal?.prevented
          ? `Recovered after the fix: all failure metrics within limits at ${clockTime(state.last.time)}.`
          : `All failure metrics within limits at ${clockTime(state.last.time)}.`}
      </p>
    )
  }
  return (
    <p className="num text-sm" role="status">
      <span className="text-risk">{what} since {clockTime(state.since!)}</span>
      <span className="text-ink-2">: {(state.label ?? "").toLowerCase()} {fmt(state.value!, state.unit)}, limit {fmt(state.limit!, state.unit)}.</span>
    </p>
  )
}
