import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api } from '../api/client'
import { applyFix } from '../state/actions'
import { fmt } from '../lib/format'
import { reachesFailure } from '../lib/graph'
import { useApp } from '../state/store'

/** A five-step walkthrough for first-time viewers. Every sentence is filled from live data. */
export function Story() {
  const { story, setStory, graph, rec, baseline, risk, sessionId, select, setRec, setBaseline, playing } = useApp()
  const label = (id?: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id ?? ''
  const mlLever = baseline ? Object.keys(baseline.naive_fix.changes)[0] : undefined
  const best = rec?.options[0]
  const lever = best ? Object.keys(best.changes)[0] : undefined
  const corr = graph?.edges.filter((e) => e.kind === 'correlation_only' && (e.source === mlLever || e.target === mlLever))
    .sort((a, b) => Math.abs(b.strength) - Math.abs(a.strength))[0]

  useEffect(() => {
    if (story === null) return
    if ((story >= 1) && (!rec || !baseline) && sessionId) {
      Promise.all([api.recommend(sessionId), api.baseline(sessionId)]).then(([r, b]) => { setRec(r); setBaseline(b) })
    }
    if (story === 0) select('failure')
    if (story === 1 && mlLever) select(mlLever)
    if (story === 2 && mlLever) select(mlLever)
    if (story === 3 && lever) select(lever)
    if (story === 4 && best && sessionId && !playing) {
      select(null)
      void applyFix('causal')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [story, rec, baseline])

  useEffect(() => {
    if (story === null) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setStory(null); select(null) }
      if (e.key === 'ArrowRight') setStory(Math.min(4, story + 1))
      if (e.key === 'ArrowLeft') setStory(Math.max(0, story - 1))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [story, setStory, select])

  const mlChanges = baseline ? Object.fromEntries(Object.entries(baseline.naive_fix.changes).map(([k, c]) => [k, c.to])) : {}
  const mlForecast = useQuery({   // shared with the comparison panel (same key)
    queryKey: ['whatif-ml', sessionId, rec?.id, JSON.stringify(mlChanges)],
    queryFn: () => api.whatIf(sessionId!, mlChanges),
    enabled: !!sessionId && !!rec && Object.keys(mlChanges).length > 0,
  })
  if (story === null) return null
  const steps = [
    `${graph?.nodes.find((n) => n.role === 'failure')?.label ?? 'The system'} right now: ${risk ? Math.round(risk.risk * 100) : '–'}% chance of failing in the next 15 minutes.`,
    baseline ? (baseline.shap_ranking[0]?.var === mlLever
      ? `A normal ML model predicts this well, and it blames ${label(mlLever).toLowerCase()} first. Its fix: change it from ${fmt(baseline.naive_fix.changes[mlLever!].from)} to ${fmt(baseline.naive_fix.changes[mlLever!].to)}.`
      : `A normal ML model predicts this well. It ranks ${label(baseline.shap_ranking[0]?.var ?? '').toLowerCase()} highest, and its fix changes ${label(mlLever).toLowerCase()} from ${fmt(baseline.naive_fix.changes[mlLever!].from)} to ${fmt(baseline.naive_fix.changes[mlLever!].to)}.`)
      : 'Asking a normal ML model what it blames…',
    reachesFailure(graph, mlLever)
      ? `${label(mlLever)} does affect failure in the causal graph, so the direction and size of the change decide everything.${mlForecast.data ? ` Run through the causal model, the ML model's fix leaves the risk at ${Math.round(mlForecast.data.risk_after * 100)}%.` : ''}`
      : corr ? `${label(mlLever)} only moves together with failures (correlation ${corr.strength.toFixed(2)}); in the causal graph it has no path to failure, so changing it should not stop failures.` : `${label(mlLever)} is not on any causal path to failure.`,
    best && lever ? `The cause runs through ${label(lever).toLowerCase()}. ${label(lever)} ${fmt(best.changes[lever].from)} to ${fmt(best.changes[lever].to)} brings the risk from ${Math.round(best.risk_before * 100)}% to ${Math.round(best.risk_after * 100)}%.` : 'Finding the fix…',
    'Applying the fix. Watch it travel along the real causes, minute by minute.',
  ]
  return (
    <div role="dialog" aria-label="Walkthrough" className="absolute right-[396px] bottom-4 z-20 w-[420px] border border-ink bg-sheet p-4 text-sm">
      <p className="num text-ink-2">Step {story + 1} of {steps.length}</p>
      <p className="mt-1 text-base" aria-live="polite">{steps[story]}</p>
      <div className="mt-3 flex gap-2">
        <button type="button" className="border border-rule px-3 py-1 disabled:opacity-40" disabled={story === 0} onClick={() => setStory(story - 1)}>Back</button>
        {story < steps.length - 1
          ? <button type="button" className="bg-ink px-3 py-1 text-sheet" onClick={() => setStory(story + 1)}>Next</button>
          : <button type="button" className="bg-ink px-3 py-1 text-sheet" onClick={() => { setStory(null); select(null) }}>Done</button>}
        <button type="button" className="ml-auto text-ink-2 underline underline-offset-2" onClick={() => { setStory(null); select(null) }}>Close</button>
      </div>
    </div>
  )
}
