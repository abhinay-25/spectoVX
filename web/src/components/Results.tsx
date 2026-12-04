import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import type { Scoreboard } from '../api/models'
import { pct } from '../lib/format'

const NAMES: Record<string, string> = {
  cloud_checkout: 'Cloud checkout service',
  factory_cell: 'CNC machining cell',
  payment_provider_slowdown: 'Payment provider slowdown',
  bad_deploy_query: 'Bad deploy (slow query)',
  cache_flush_storm: 'Cache flush storm',
  traffic_surge: 'Traffic surge',
  host_contention_burst: 'Noisy neighbour (hidden)',
  pump_degradation: 'Coolant pump degrading (hidden)',
  ambient_heatwave: 'Heatwave',
  dull_tool: 'Dull tool',
}
const name = (id: string) => NAMES[id] ?? (id.charAt(0).toUpperCase() + id.slice(1)).replaceAll('_', ' ')
const p0 = (x: number | null | undefined) => pct(x === null || x === undefined ? x : Math.abs(x) < 0.005 ? 0 : x)

function Board({ sb }: { sb: Scoreboard }) {
  const c = sb.summary.causal, b = sb.summary.baseline, w = sb.summary.causal_monitoring
  const rows: [string, string, string][] = [
    ['Incidents prevented (90% of failing minutes avoided)', p0(c.prevented_rate), p0(b.prevented_rate)],
    ['Failing minutes avoided, on average', p0(c.mean_failure_reduction), p0(b.mean_failure_reduction)],
    ['Picked a lever that cannot fix it', p0(c.wrong_lever_rate), p0(b.wrong_lever_rate)],
    ['Handed back to humans', p0(c.abstain_rate ?? 0), '–'],
    ...(w ? [
      ['Watching every 4 minutes instead: incidents prevented', p0(w.prevented_rate), p0(b.prevented_rate)],
      ['Watching every 4 minutes instead: failing minutes avoided', p0(w.mean_failure_reduction), p0(b.mean_failure_reduction)],
    ] as [string, string, string][] : []),
  ]
  return (
    <>
      <table className="num mt-4 w-full border-collapse text-left">
        <thead><tr className="border-b border-ink text-sm">
          <th className="py-2 font-medium">Measure ({sb.summary.n_incidents} incidents that hurt)</th>
          <th className="py-2 font-medium text-cause">Causal engine</th>
          <th className="py-2 font-medium text-ink-2">ML model (LightGBM + SHAP)</th>
        </tr></thead>
        <tbody>{rows.map(([k, x, y]) => (
          <tr key={k} className="border-b border-rule"><td className="py-2 font-sans">{k}</td><td className="py-2 text-lg">{x}</td><td className="py-2 text-lg text-ink-2">{y}</td></tr>
        ))}</tbody>
      </table>
      <table className="num mt-4 w-full border-collapse text-left text-sm">
        <thead><tr className="border-b border-ink"><th className="py-2 font-medium">Fault</th><th className="py-2 font-medium">Incidents</th>
          <th className="py-2 font-medium">Fixable by one lever</th><th className="py-2 font-medium text-cause">Causal prevented</th><th className="py-2 font-medium text-ink-2">ML prevented</th>
          {w && <th className="py-2 font-medium text-cause">Causal, watching</th>}</tr></thead>
        <tbody>{Object.entries(sb.summary.by_fault).map(([f, v]) => (
          <tr key={f} className="border-b border-rule">
            <td className="py-2 font-sans">{name(f)}</td><td>{v.n}</td><td>{v.fixable_by_a_lever}</td><td>{v.causal_prevented}</td><td className="text-ink-2">{v.ml_prevented}</td>{w && <td>{v.causal_monitor_prevented ?? '–'}</td>}
          </tr>
        ))}</tbody>
      </table>
      <p className="mt-2 text-sm text-ink-2">
        Reproduce: <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.scoreboard --domain {String(sb.params.domain ?? 'cloud_checkout')} --seed {String(sb.params.seed)}</code>
      </p>
    </>
  )
}

/** Evidence: many random incidents on known domains, and systems nobody designed, judged by ground truth. */
export function Results() {
  const q = useQuery({ queryKey: ['results'], queryFn: api.results })
  const boards = useMemo(() => q.data?.scoreboards ?? [], [q.data])
  const domains = useMemo(() => [...new Set(boards.map((b) => String(b.params.domain ?? 'cloud_checkout')))], [boards])
  const [dom, setDom] = useState<string | null>(null)
  const [seed, setSeed] = useState<string | null>(null)
  if (q.isPending) return <main className="p-8 text-ink-2">Loading results…</main>
  if (q.isError) return <main className="p-8 text-risk">{(q.error as Error).message}</main>
  const d = dom ?? domains[0]
  const ofDomain = boards.filter((b) => String(b.params.domain ?? 'cloud_checkout') === d)
  const sb = ofDomain.find((b) => String(b.params.seed) === seed) ?? ofDomain[0]
  type Loop = { prevented: number; mean_reduction: number } | null
  const g = q.data.generalization as null | {
    n_systems: number; engine_errors?: number; params: { seed: number }
    discovery: { precision: number; recall: number; ancestral_precision: number }
    fixable: Record<string, number | null>; unfixable_by_one_lever: Record<string, number | null>
    closed_loop?: Record<'fixable' | 'all', { causal: Loop; ml: Loop }>
    unexplained_links?: { flags: number; truly_related: number; systems_with_a_flag: number }
  }
  const genRows: [string, string, string][] = !g ? [] : [
    ['Cause-and-effect links found that are real (direct or indirect)', p0(g.discovery.ancestral_precision), '–'],
    ['True links found (recall)', p0(g.discovery.recall), '–'],
    [`One shot, fixable incidents (${g.fixable.n}): avoided at least half the failing minutes`, p0(g.fixable.causal_prevented_half), p0(g.fixable.ml_prevented_half)],
    ['One shot, fixable incidents: failing minutes avoided, on average', p0(g.fixable.causal_mean_reduction), p0(g.fixable.ml_mean_reduction)],
    ...(g.closed_loop?.fixable.causal && g.closed_loop.fixable.ml ? [
      ['Two attempts with learning, fixable incidents: prevented', p0(g.closed_loop.fixable.causal.prevented), p0(g.closed_loop.fixable.ml.prevented)],
      ['Two attempts with learning, fixable incidents: failing minutes avoided', p0(g.closed_loop.fixable.causal.mean_reduction), p0(g.closed_loop.fixable.ml.mean_reduction)],
    ] as [string, string, string][] : []),
    ...(g.unexplained_links ? [[`Unexplained links flagged: ${g.unexplained_links.flags} in ${g.unexplained_links.systems_with_a_flag} systems`,
      `${g.unexplained_links.truly_related} truly related`, '–'] as [string, string, string]] : []),
    [`No single lever can fix it (${g.unfixable_by_one_lever.n}): said so instead of guessing`, String(g.unfixable_by_one_lever.causal_abstained), '–'],
  ]
  const bench = q.data.benchmark as null | {
    params: { seeds_per_size: number; machine: string }
    by_size: Record<string, { discovery_s: number; fit_s: number; recommend_s: number; precision: number; recall: number; ancestral_precision: number }>
  }
  const tab = (active: boolean) => `border-b-2 px-3 py-1 text-sm ${active ? 'border-ink' : 'border-transparent text-ink-2 hover:text-ink'}`
  return (
    <main className="mx-auto w-full max-w-[1100px] overflow-y-auto p-8">
      <h2 className="text-2xl">Does the fix actually work?</h2>
      <p className="mt-2 max-w-[70ch] text-ink-2">
        Random incidents injected at the busiest times. Each method is asked 8 minutes after the fault starts and again
        4 minutes later, and the next hour is measured in the simulator against doing nothing from the same moment. A lever
        counts as right only if it really works when tried alone. The last two rows give the engine what the live control
        room gives it: a look every 4 minutes, so it can say &ldquo;not yet&rdquo; until risk rises. The ML model proposes a
        fix whenever asked, so its numbers do not change.
      </p>
      {boards.length > 0 && (
        <section className="mt-6" aria-label="Scoreboard">
          <div className="flex flex-wrap items-end gap-6">
            <nav aria-label="Domain" className="flex">{domains.map((x) => (
              <button key={x} type="button" className={tab(x === d)} onClick={() => { setDom(x); setSeed(null) }}>{name(x)}</button>))}
            </nav>
            <nav aria-label="History" className="flex items-center text-sm"><span className="mr-1 text-ink-2">History</span>{ofDomain.map((b) => (
              <button key={String(b.params.seed)} type="button" className={tab(b === sb)} onClick={() => setSeed(String(b.params.seed))}>{String(b.params.seed)}</button>))}
            </nav>
          </div>
          {sb && <Board sb={sb} />}
        </section>
      )}
      {g && (
        <section className="mt-10" aria-label="Generalisation">
          <h2 className="text-2xl">Systems nobody designed</h2>
          <p className="mt-2 max-w-[70ch] text-ink-2">
            {g.n_systems} systems invented at random: random size, wiring, delays, nonlinear effects, levers, costs and failure
            rule, on seeds never used while building the engine. No hints given: everything is discovered from data.
            Engine crashes: {g.engine_errors ?? 0}.
          </p>
          <table className="num mt-4 w-full border-collapse text-left">
            <thead><tr className="border-b border-ink text-sm"><th className="py-2 font-medium">Measure</th>
              <th className="py-2 font-medium text-cause">Causal engine</th><th className="py-2 font-medium text-ink-2">ML model</th></tr></thead>
            <tbody>{genRows.map(([k, x, y]) => (
              <tr key={k} className="border-b border-rule"><td className="py-2 font-sans">{k}</td><td className="py-2 text-lg">{x}</td><td className="py-2 text-lg text-ink-2">{y}</td></tr>
            ))}
            </tbody>
          </table>
          <p className="mt-2 text-sm text-ink-2">Reproduce: <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.generalization --n {g.n_systems} --seed {g.params.seed}</code></p>
        </section>
      )}
      {bench && (
        <section className="mt-10" aria-label="How it scales">
          <h2 className="text-2xl">How it scales</h2>
          <p className="mt-2 max-w-[70ch] text-ink-2">
            Random systems of growing size, {bench.params.seeds_per_size} per size, same history length, one core per fit.
            Discovery is the step that grows; the rest stays in seconds.
          </p>
          <table className="num mt-4 w-full border-collapse text-left">
            <thead><tr className="border-b border-ink text-sm">
              <th className="py-2 font-medium">Variables</th><th className="py-2 font-medium">Discovery</th>
              <th className="py-2 font-medium">Model fit</th><th className="py-2 font-medium">Recommendation</th>
              <th className="py-2 font-medium">Links found that are real</th><th className="py-2 font-medium">True links found</th>
            </tr></thead>
            <tbody>{Object.entries(bench.by_size).map(([n, v]) => (
              <tr key={n} className="border-b border-rule">
                <td className="py-2">{n}</td><td className="py-2">{v.discovery_s.toFixed(1)} s</td><td className="py-2">{v.fit_s.toFixed(1)} s</td>
                <td className="py-2">{v.recommend_s.toFixed(1)} s</td><td className="py-2">{p0(v.ancestral_precision)}</td><td className="py-2">{p0(v.recall)}</td>
              </tr>
            ))}</tbody>
          </table>
          <p className="mt-2 text-sm text-ink-2">Machine: {bench.params.machine}. Reproduce: <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.benchmark</code></p>
        </section>
      )}
    </main>
  )
}
