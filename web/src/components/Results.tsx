import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { pct } from '../lib/format'
import { useApp } from '../state/store'

const FAULT_LABEL: Record<string, string> = {
  payment_provider_slowdown: 'Payment provider slowdown',
  bad_deploy_query: 'Bad deploy (slow query)',
  cache_flush_storm: 'Cache flush storm',
  traffic_surge: 'Traffic surge',
  host_contention_burst: 'Noisy neighbour (hidden)',
}

const humanize = (id: string) => FAULT_LABEL[id] ?? (id.charAt(0).toUpperCase() + id.slice(1)).replaceAll('_', ' ')

/** The scoreboard: many random incidents, judged by the simulator's ground truth. */
export function Results() {
  const systemId = useApp((s) => s.systemId)
  const q = useQuery({ queryKey: ['scoreboard', systemId], queryFn: () => api.scoreboard(systemId) })
  if (q.isPending) return <main className="p-8 text-ink-2">Loading results…</main>
  if (q.isError) return <main className="p-8 text-risk">{(q.error as Error).message}</main>
  const sb = q.data
  const c = sb.summary.causal, b = sb.summary.baseline
  const rows: [string, string, string][] = [
    ['Incidents prevented (90% of failing minutes avoided)', pct(c.prevented_rate), pct(b.prevented_rate)],
    ['Failing minutes avoided, on average', pct(c.mean_failure_reduction), pct(b.mean_failure_reduction)],
    ['Picked a lever that cannot fix it', pct(c.wrong_lever_rate), pct(b.wrong_lever_rate)],
    ['Handed back to humans', pct(c.abstain_rate ?? 0), '–'],
    ['Time to first recommendation', `${c.mean_time_to_recommendation_s ?? '–'} s`, '–'],
  ]
  return (
    <main className="mx-auto w-full max-w-[1100px] overflow-y-auto p-8">
      <h2 className="text-2xl">Does the fix actually work?</h2>
      <p className="mt-2 max-w-[70ch] text-ink-2">
        {sb.summary.n_incidents} random incidents that hurt users, injected at lunch and dinner peaks. Each method gets two
        attempts. The outcome over the next hour is measured in the simulator, against doing nothing from the same moment.
      </p>
      <table className="num mt-6 w-full border-collapse text-left">
        <thead><tr className="border-b border-ink text-sm">
          <th className="py-2 font-medium">Measure</th>
          <th className="py-2 font-medium text-cause">Causal engine</th>
          <th className="py-2 font-medium text-ink-2">ML model (LightGBM + SHAP)</th>
        </tr></thead>
        <tbody>{rows.map(([k, x, y]) => (
          <tr key={k} className="border-b border-rule"><td className="py-2 font-sans">{k}</td><td className="py-2 text-lg">{x}</td><td className="py-2 text-lg text-ink-2">{y}</td></tr>
        ))}</tbody>
      </table>
      <h3 className="mt-8 text-lg">By kind of fault</h3>
      <table className="num mt-2 w-full border-collapse text-left text-sm">
        <thead><tr className="border-b border-ink"><th className="py-2 font-medium">Fault</th><th className="py-2 font-medium">Incidents</th>
          <th className="py-2 font-medium">Fixable by one lever</th><th className="py-2 font-medium text-cause">Causal prevented</th><th className="py-2 font-medium text-ink-2">ML prevented</th></tr></thead>
        <tbody>{Object.entries(sb.summary.by_fault).map(([f, v]) => (
          <tr key={f} className="border-b border-rule">
            <td className="py-2 font-sans">{humanize(f)}</td><td>{v.n}</td><td>{v.fixable_by_a_lever}</td>
            <td>{v.causal_prevented}</td><td className="text-ink-2">{v.ml_prevented}</td>
          </tr>
        ))}</tbody>
      </table>
      <p className="mt-6 max-w-[70ch] text-sm text-ink-2">
        Seed {String(sb.params.seed)}, {String(sb.params.n_requested)} incidents requested, {String(sb.params.harmless_skipped)} skipped because they never hurt users.
        Reproduce with <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.scoreboard --seed {String(sb.params.seed)}</code>.
      </p>
    </main>
  )
}
