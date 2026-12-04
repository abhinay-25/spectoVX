import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, MODE } from '../../api/client'
import { applyFix } from '../../state/actions'
import type { InterventionOption, Recommendation } from '../../api/models'
import { fmt, lc, pct, stepsAsTime } from '../../lib/format'
import { buildReport, downloadText } from '../../lib/report'
import { useApp } from '../../state/store'

function labelOf(id: string) {
  const g = useApp.getState().graph
  return g?.nodes.find((n) => n.id === id)?.label ?? id
}

function changesText(o: InterventionOption) {
  return Object.entries(o.changes).map(([k, c]) => `${labelOf(k)} ${fmt(c.from)} to ${fmt(c.to)}`).join(', ')
}

function verb(from: number, to: number) {
  const up = to > from
  const by = from !== 0 ? ` by ${Math.round(Math.abs((to - from) / from) * 100)}%` : ''
  return `${up ? 'Raising' : 'Reducing'} ${'%s'}${by} (${fmt(from)} to ${fmt(to)})`
}

function list(names: string[]) {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}`
}

/** The problem statement's sentence: what the fix does, and which levers would barely help. */
function LeverSentence({ rec, o, horizon }: { rec: Recommendation; o: InterventionOption; horizon: string }) {
  const moves = Object.entries(o.changes).map(([k, c]) => verb(c.from, c.to).replace('%s', lc(labelOf(k))))
  const first = moves.join(' and ')
  const severity = rec.mode === 'severity'
  const mine = (rec.levers ?? []).filter((l) => l.var in o.changes)
  const cut = mine.length ? Math.max(...mine.map((l) => l.effect)) : null
  const effect = severity
    ? `is predicted to ${cut != null ? `remove ${pct(cut)} of` : 'reduce'} how far ${rec.root ? lc(labelOf(rec.root)) : 'the failing signal'} is from normal`
    : `is predicted to cut failure risk from ${pct(o.risk_before)} to ${pct(o.risk_after)} in ${horizon}`
  const weak = (rec.levers ?? []).filter((l) => l.verdict === 'negligible' && !(l.var in o.changes))
  const names = weak.map((l) => lc(labelOf(l.var)))
  const stays = !severity && weak.every((l) => l.risk_after != null)
    ? ` (risk stays at ${list([...new Set(weak.map((l) => pct(l.risk_after!)))])})` : ''
  return (
    <p className="mt-1 text-sm" data-testid="lever-sentence">
      {first.charAt(0).toUpperCase() + first.slice(1)} {effect}
      {weak.length > 0 ? <>, while changing {list(names)} produces negligible improvement{stays}.</> : '.'}
    </p>
  )
}

function Sure({ o }: { o: InterventionOption }) {
  const g = useApp((s) => s.graph)
  const edges = o.path_edge_ids.map((id) => g?.edges.find((e) => e.id === id)).filter(Boolean)
  const tested = edges.filter((e) => e!.origin === 'discovered' && e!.n_boot > 0)
  const weakest = tested.length ? tested.reduce((a, b) => (a!.stability < b!.stability ? a : b)) : null
  const links = edges.filter((e) => e!.origin !== 'definition')
  const confirmed = links.filter((e) => e!.tests?.verdict === 'confirmed')
  return (
    <p className="text-sm">
      <span className="text-ink-2">How sure we are: </span>
      {pct(o.confidence)}
      {weakest && <span className="text-ink-2">. Weakest link holds in {Math.round(weakest.stability * weakest.n_boot)} of {weakest.n_boot} re-tests</span>}
      {edges.some((e) => e!.origin === 'knowledge') && <span className="text-ink-2">; one link is from your knowledge</span>}
      {confirmed.length > 0 && <span className="text-ink-2">; {confirmed.length === links.length ? 'every link' : `${confirmed.length} of ${links.length} links`} on this path confirmed by past changes to a lever</span>}.
    </p>
  )
}

/** The recommended fix, the ML model's fix, and what happened when each was applied. */
export function FixPanel() {
  const { sessionId, rec, setRec, baseline, setBaseline, verify, playing, graph, risk, job, systemId, uploaded } = useApp()
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  const report = () => {
    const s = useApp.getState()
    if (!spec.data) return
    downloadText(`incident-report-${s.sessionId ?? 'session'}.md`, buildReport({
      spec: spec.data, graph: s.graph, ticks: s.ticks, rec: s.rec, baseline: s.baseline, verify: s.verify,
      sessionId: s.sessionId, recorded: MODE === 'fixtures', playgroundSeed: s.playground?.seed ?? null,
    }))
  }
  const ready = !!graph && risk !== null   // risk is only estimated once the equations are fitted
  const [showMore, setShowMore] = useState(false)
  const find = useMutation({
    mutationFn: async () => {
      const [r, b] = await Promise.all([api.recommend(sessionId!), api.baseline(sessionId!)])
      setRec(r)
      setBaseline(b)
    },
  })
  const apply = useMutation({ mutationFn: applyFix })
  const best = rec?.options[0]
  const fixChanges = best ? Object.fromEntries(Object.entries(best.changes).map(([k, c]) => [k, c.to])) : null
  const fixWi = useQuery({
    queryKey: ['whatif', sessionId, fixChanges, 'fix'],
    queryFn: () => api.whatIf(sessionId!, fixChanges!),
    enabled: !!sessionId && !!fixChanges,
    staleTime: Infinity,
  })
  const setEffects = useApp((s) => s.setEffects)
  const pendingCount = useApp((s) => Object.keys(s.pending).length)
  useEffect(() => {
    if (pendingCount) return   // a what-if in progress owns the graph
    if (fixWi.data && best) setEffects({ source: 'fix', items: fixWi.data.downstream ?? [] })
    else if (useApp.getState().effects?.source === 'fix') setEffects(null)
  }, [fixWi.data, best, pendingCount, setEffects])
  if (!rec) {
    return (
      <section aria-label="Recommended fix" className="border-t border-rule py-4">
        <h2 className="text-sm text-ink-2">Recommended fix</h2>
        <p className="mt-1 text-sm">
          {ready ? 'Find the smallest change that brings the risk under target.'
            : `The engine is learning from history${job?.message ? `: ${job.message.toLowerCase()}` : ''}.`}
        </p>
        <button type="button" disabled={!sessionId || !ready || find.isPending} onClick={() => find.mutate()}
          className="mt-3 rounded-[var(--radius-ctl)] bg-ink px-4 py-2 text-sm text-sheet disabled:opacity-50">
          {find.isPending ? 'Finding the fix…' : ready ? 'Find the fix' : 'Learning…'}
        </button>
        {find.isError && <p className="mt-2 text-sm text-risk">{(find.error as Error).message}. Try again.</p>}
      </section>
    )
  }
  return (
    <section aria-label="Recommended fix" className="border-t border-rule py-4">
      <div className="flex items-baseline justify-between">
        <h2 className="text-sm text-ink-2">Recommended fix</h2>
        <button type="button" disabled={find.isPending || !!playing} onClick={() => find.mutate()}
          className="text-sm text-ink-2 underline underline-offset-2 disabled:opacity-50">
          {find.isPending ? 'Asking…' : 'Ask again'}
        </button>
      </div>
      {best ? (
        <>
          <p className="mt-1 text-xl text-act-ink">{changesText(best)}</p>
          <LeverSentence rec={rec} o={best} horizon={stepsAsTime(spec.data?.failure.horizon_steps ?? 15, spec.data?.time_step)} />
          <p className="num mt-1 text-sm text-ink-2">
            Risk {pct(best.risk_before)} to {pct(best.risk_after)}. Cost {best.cost.toFixed(2)}
          </p>
          <p className="mt-2 text-sm"><span className="text-ink-2">Why this fix: </span>{best.explanation}</p>
          <Sure o={best} />
          {best.refutation?.checked && (
            <p className="mt-1 text-sm">
              <span className="text-ink-2">Checked: </span>
              <span className={best.refutation.passed ? '' : 'text-risk'}>{best.refutation.note}</span>
            </p>
          )}
          {best.extrapolation && <p className="mt-1 text-sm text-risk">This setting is outside anything seen in the data.</p>}
        </>
      ) : null}
      {!best && !rec.abstain && (
        <p className="mt-1 text-sm">
          {risk && risk.risk > rec.target_risk
            ? <>When asked, the risk was under the {pct(rec.target_risk)} target. It has risen to {pct(risk.risk)} since: ask again.</>
            : <>The risk is under the {pct(rec.target_risk)} target right now, so no change is needed. Ask again if it rises.</>}
        </p>
      )}
      {rec.abstain && (
        <div className="mt-2 border-l-2 border-ink-2 pl-3 text-sm">
          <p>{rec.abstain_reason}</p>
          {rec.next_step && <p className="text-ink-2">Next step: {rec.next_step}</p>}
        </div>
      )}
      {uploaded && best && (
        <p className="mt-3 border-l-2 border-act pl-3 text-sm">
          This is your recorded history, not a simulator, so the fix cannot be tried here. Test it the safe way first:
          one machine or one shift, then compare with the forecast above.
        </p>
      )}
      <div className={`mt-3 flex flex-wrap gap-2 ${uploaded ? 'hidden' : ''}`}>
        {best && (
          <button type="button" disabled={apply.isPending || !!playing} onClick={() => apply.mutate('causal')}
            className="rounded-[var(--radius-ctl)] bg-act-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
            Apply fix
          </button>
        )}
        {baseline && (
          <button type="button" disabled={apply.isPending || !!playing} onClick={() => apply.mutate('baseline')}
            className="rounded-[var(--radius-ctl)] border border-corr px-4 py-2 text-sm text-ink-2 hover:border-ink-2 disabled:opacity-50">
            Try the ML model's fix
          </button>
        )}
      </div>
      {(['causal', 'baseline'] as const).map((k) => verify[k] && !playing && (
        <p key={k} className={`num mt-2 text-sm ${verify[k]!.prevented ? 'text-ok' : 'text-risk'}`} role="status">
          {k === 'causal' ? 'Fix applied. ' : "ML model's fix applied. "}
          {verify[k]!.prevented ? 'Failure prevented in simulation' : 'Failure not prevented'}:
          {' '}{verify[k]!.failure_steps_before} failing minutes in the next hour without action, {verify[k]!.failure_steps_after} with it.
        </p>
      ))}
      {(verify.causal || verify.baseline) && !playing && spec.data && (
        <button type="button" onClick={report} className="mt-2 text-sm underline underline-offset-2">
          Download incident report
        </button>
      )}
      {rec.options.length > 1 && (
        <div className="mt-2 text-sm">
          <button type="button" className="text-ink-2 underline underline-offset-2" onClick={() => setShowMore(!showMore)}
            aria-expanded={showMore}>
            {showMore ? 'Hide' : `${rec.options.length - 1} other ${rec.options.length - 1 === 1 ? 'fix' : 'fixes'}`}
          </button>
          {showMore && rec.options.slice(1).map((o) => (
            <p key={o.id} className="num mt-1">{changesText(o)}: risk {pct(o.risk_after)}, cost {o.cost.toFixed(2)}, sure {pct(o.confidence)}</p>
          ))}
        </div>
      )}
    </section>
  )
}
