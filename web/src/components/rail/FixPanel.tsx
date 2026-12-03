import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { InterventionOption } from '../../api/models'
import { pct } from '../../lib/format'
import { useApp } from '../../state/store'

function labelOf(id: string) {
  const g = useApp.getState().graph
  return g?.nodes.find((n) => n.id === id)?.label ?? id
}

function changesText(o: InterventionOption) {
  return Object.entries(o.changes).map(([k, c]) => `${labelOf(k)} ${c.from} to ${c.to}`).join(', ')
}

function Sure({ o }: { o: InterventionOption }) {
  const g = useApp((s) => s.graph)
  const edges = o.path_edge_ids.map((id) => g?.edges.find((e) => e.id === id)).filter(Boolean)
  const tested = edges.filter((e) => e!.origin === 'discovered' && e!.n_boot > 0)
  const weakest = tested.length ? tested.reduce((a, b) => (a!.stability < b!.stability ? a : b)) : null
  return (
    <p className="text-sm">
      <span className="text-ink-2">How sure we are: </span>
      {pct(o.confidence)}
      {weakest && <span className="text-ink-2">. Weakest link holds in {Math.round(weakest.stability * weakest.n_boot)} of {weakest.n_boot} re-tests</span>}
      {edges.some((e) => e!.origin === 'knowledge') && <span className="text-ink-2">; one link is from your knowledge</span>}.
    </p>
  )
}

/** The recommended fix, the ML model's fix, and what happened when each was applied. */
export function FixPanel() {
  const { sessionId, rec, setRec, baseline, setBaseline, verify, setVerify, setPlaying, playing } = useApp()
  const [showMore, setShowMore] = useState(false)
  const find = useMutation({
    mutationFn: async () => {
      const [r, b] = await Promise.all([api.recommend(sessionId!), api.baseline(sessionId!)])
      setRec(r)
      setBaseline(b)
    },
  })
  const apply = useMutation({
    mutationFn: async (which: 'causal' | 'baseline') => {
      const opt = which === 'causal' ? rec!.options[0] : baseline!.naive_fix
      const changes = Object.fromEntries(Object.entries(opt.changes).map(([k, c]) => [k, c.to]))
      setPlaying(which)               // the pulse plays while the system verifies
      const v = await api.verify(sessionId!, which, changes)
      setVerify(which, v)
      return v
    },
  })
  const best = rec?.options[0]
  if (!rec) {
    return (
      <section aria-label="Recommended fix" className="border-t border-rule py-4">
        <h2 className="text-sm text-ink-2">Recommended fix</h2>
        <p className="mt-1 text-sm">Find the smallest change that brings the risk under target.</p>
        <button type="button" disabled={!sessionId || find.isPending} onClick={() => find.mutate()}
          className="mt-3 rounded-[var(--radius-ctl)] bg-ink px-4 py-2 text-sm text-sheet disabled:opacity-50">
          {find.isPending ? 'Finding the fix…' : 'Find the fix'}
        </button>
        {find.isError && <p className="mt-2 text-sm text-risk">{(find.error as Error).message}. Try again.</p>}
      </section>
    )
  }
  return (
    <section aria-label="Recommended fix" className="border-t border-rule py-4">
      <h2 className="text-sm text-ink-2">Recommended fix</h2>
      {best ? (
        <>
          <p className="mt-1 text-xl text-act">{changesText(best)}</p>
          <p className="num mt-1 text-sm">
            Risk {pct(best.risk_before)} <span className="text-ink-2">to</span> {pct(best.risk_after)}
            <span className="text-ink-2"> in 15 min. Cost {best.cost.toFixed(2)}</span>
          </p>
          <p className="mt-2 text-sm"><span className="text-ink-2">Why this fix: </span>{best.explanation}</p>
          <Sure o={best} />
          {best.extrapolation && <p className="mt-1 text-sm text-risk">This setting is outside anything seen in the data.</p>}
        </>
      ) : null}
      {rec.abstain && (
        <div className="mt-2 border-l-2 border-ink-2 pl-3 text-sm">
          <p>{rec.abstain_reason}</p>
          {rec.next_step && <p className="text-ink-2">Next step: {rec.next_step}</p>}
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {best && (
          <button type="button" disabled={apply.isPending || !!playing} onClick={() => apply.mutate('causal')}
            className="rounded-[var(--radius-ctl)] bg-act px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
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
