import { useApp } from '../../state/store'
import { fmt, pct } from '../../lib/format'

/** Side by side: what a predictive model blames vs what the causal graph says actually causes failure. */
export function Compare() {
  const { baseline, rec, graph } = useApp()
  if (!baseline || !rec) return null
  const label = (id: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id
  const top = baseline.shap_ranking.slice(0, 3)
  const mlLever = Object.keys(baseline.naive_fix.changes)[0]
  const best = rec.options[0]
  const path = best ? best.path_edge_ids.map((id) => graph?.edges.find((e) => e.id === id)).filter(Boolean) : []
  const chain = path.length ? [path[0]!.source, ...path.map((e) => e!.target)] : []
  const causalLever = best ? Object.keys(best.changes)[0] : null
  const mlChange = baseline.naive_fix.changes[mlLever]
  const corr = graph?.edges.find((e) => e.kind === 'correlation_only' && (e.source === mlLever || e.target === mlLever))
  return (
    <section aria-label="ML model compared with causal analysis" className="border-t border-rule py-4">
      <div className="grid grid-cols-2 gap-4">
        <div>
          <h2 className="text-sm text-ink-2">What the ML model blames</h2>
          <ul className="mt-2 space-y-1.5">
            {top.map((t) => (
              <li key={t.var} className="text-sm">
                <div className="flex justify-between"><span>{label(t.var)}</span><span className="num text-ink-2">{pct(t.importance)}</span></div>
                <svg width="100%" height={6} aria-hidden><line x1={0} x2={`${Math.max(4, t.importance * 100 / top[0].importance)}%`} y1={3} y2={3} stroke="var(--color-corr)" strokeWidth={4} strokeDasharray="4 3" /></svg>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-ink-2">Its fix: {label(mlLever)} {fmt(mlChange.from)} to {fmt(mlChange.to)}.</p>
        </div>
        <div>
          <h2 className="text-sm text-ink-2">What actually causes it</h2>
          <ol className="mt-2 space-y-1 text-sm">
            {chain.map((n, i) => (
              <li key={n + i} className="flex items-center gap-2">
                <svg width={10} height={10} aria-hidden><circle cx={5} cy={5} r={4} fill="none" stroke="var(--color-cause)" strokeWidth={2} /></svg>
                <span className={n === 'failure' ? 'text-risk' : ''}>{n === 'failure' ? 'Failure' : label(n)}</span>
              </li>
            ))}
          </ol>
          {!chain.length && <p className="mt-2 text-sm text-ink-2">No reliable causal path found.</p>}
        </div>
      </div>
      {causalLever && mlLever !== causalLever && (
        <p className="mt-3 text-sm">
          The ML model blames {label(mlLever).toLowerCase()} because it rises and falls with failures
          {corr ? ` (correlation ${corr.strength.toFixed(2)})` : ''}. Changing it does not cause failures to stop.
          The cause runs through {label(causalLever).toLowerCase()}.
        </p>
      )}
    </section>
  )
}
