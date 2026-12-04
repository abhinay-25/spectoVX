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
const TRAITS: Record<string, string> = {
  feedback: 'Feedback loop', heavy_tails: 'Heavy-tailed noise', interactions: 'Interactions and thresholds',
  long_delays: 'Delays up to 5 steps', missing: 'Missing data and outages', regime_change: 'Behaviour changes mid-history',
  scales: 'Extreme scales', time_step: '30-second or hourly steps',
}
const name = (id: string) => NAMES[id] ?? (id.charAt(0).toUpperCase() + id.slice(1)).replaceAll('_', ' ')
/** Share of failing minutes avoided; a negative share means the change added failing minutes. */
const red = (x: number | null | undefined) => (x !== null && x !== undefined && x < -0.005 ? `${pct(-x)} more failing` : p0(x))
const cost = (x: number | undefined) => (x === undefined ? '–' : x.toFixed(2))
const p0 = (x: number | null | undefined) => pct(x === null || x === undefined ? x : Math.abs(x) < 0.005 ? 0 : x)

function Board({ sb }: { sb: Scoreboard }) {
  const c = sb.summary.causal, b = sb.summary.baseline, w = sb.summary.causal_monitoring
  const gr = (sb.summary as { granger?: typeof b }).granger
  const g3 = (x: number | null | undefined) => (gr ? p0(x) : '–')
  const rows: [string, string, string, string][] = [
    ['Incidents prevented (90% of failing minutes avoided)', p0(c.prevented_rate), p0(b.prevented_rate), g3(gr?.prevented_rate)],
    ['Failing minutes avoided, on average', red(c.mean_failure_reduction), red(b.mean_failure_reduction), gr ? red(gr.mean_failure_reduction) : '–'],
    ['Picked a lever that cannot fix it', p0(c.wrong_lever_rate), p0(b.wrong_lever_rate), g3(gr?.wrong_lever_rate)],
    ['Handed back to humans', p0(c.abstain_rate ?? 0), '–', '–'],
    ...((c as { mean_cost?: number }).mean_cost !== undefined ? [[
      'Cost of the changes made, on average (lower is better)',
      cost((c as { mean_cost?: number }).mean_cost), cost((b as { mean_cost?: number }).mean_cost), gr ? cost((gr as { mean_cost?: number }).mean_cost) : '–',
    ] as [string, string, string, string]] : []),
    ...(w ? [
      ['Watching every 4 minutes instead: incidents prevented', p0(w.prevented_rate), p0(b.prevented_rate), g3(gr?.prevented_rate)],
      ['Watching every 4 minutes instead: failing minutes avoided', red(w.mean_failure_reduction), red(b.mean_failure_reduction), gr ? red(gr.mean_failure_reduction) : '–'],
    ] as [string, string, string, string][] : []),
  ]
  return (
    <>
      <table className="num mt-4 w-full border-collapse text-left">
        <thead><tr className="border-b border-ink text-sm">
          <th className="py-2 font-medium">Measure ({sb.summary.n_incidents} incidents that hurt)</th>
          <th className="py-2 font-medium text-cause">Causal engine</th>
          <th className="py-2 font-medium text-ink-2">ML model (LightGBM + SHAP)</th>
          {gr && <th className="py-2 font-medium text-ink-2">Granger root cause</th>}
        </tr></thead>
        <tbody>{rows.map(([k, x, y, z]) => (
          <tr key={k} className="border-b border-rule"><td className="py-2 font-sans">{k}</td><td className="py-2 text-lg">{x}</td><td className="py-2 text-lg text-ink-2">{y}</td>
            {gr && <td className="py-2 text-lg text-ink-2">{z}</td>}</tr>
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
  type Loop = { prevented: number; mean_reduction: number; mean_cost?: number; cost_per_prevented?: number } | null
  const g = q.data.generalization as null | {
    n_systems: number; engine_errors?: number; params: { seed: number }
    discovery: { precision: number; recall: number; ancestral_precision: number }
    fixable: Record<string, number | null>; unfixable_by_one_lever: Record<string, number | null>
    closed_loop?: Record<'fixable' | 'all', { causal: Loop; ml: Loop; granger?: Loop }>
    unexplained_links?: { flags: number; truly_related: number; systems_with_a_flag: number }
  }
  const gl = (k: 'fixable' | 'all', key: 'prevented' | 'mean_reduction') => {
    const x = g?.closed_loop?.[k].granger
    return x ? p0(x[key]) : '–'
  }
  const hasGranger = !!g?.closed_loop?.all.granger
  const genRows: [string, string, string, string?][] = !g ? [] : [
    ['Cause-and-effect links found that are real (direct or indirect)', p0(g.discovery.ancestral_precision), '–'],
    ['True links found (recall)', p0(g.discovery.recall), '–'],
    [`One shot, fixable incidents (${g.fixable.n}): avoided at least half the failing minutes`, p0(g.fixable.causal_prevented_half), p0(g.fixable.ml_prevented_half)],
    ['One shot, fixable incidents: failing minutes avoided, on average', p0(g.fixable.causal_mean_reduction), p0(g.fixable.ml_mean_reduction)],
    ...(g.closed_loop?.fixable.causal && g.closed_loop.fixable.ml ? [
      ['Two attempts with learning, fixable incidents: prevented', p0(g.closed_loop.fixable.causal.prevented), p0(g.closed_loop.fixable.ml.prevented), gl('fixable', 'prevented')],
      ['Two attempts with learning, fixable incidents: failing minutes avoided', p0(g.closed_loop.fixable.causal.mean_reduction), p0(g.closed_loop.fixable.ml.mean_reduction), gl('fixable', 'mean_reduction')],
      ['Two attempts with learning, all incidents: prevented', p0(g.closed_loop.all.causal?.prevented), p0(g.closed_loop.all.ml?.prevented), gl('all', 'prevented')],
      ...(g.closed_loop.all.causal?.cost_per_prevented !== undefined ? [
        ['All incidents: cost of the changes per incident prevented (lower is better)', cost(g.closed_loop.all.causal?.cost_per_prevented),
          cost(g.closed_loop.all.ml?.cost_per_prevented), g.closed_loop.all.granger ? cost(g.closed_loop.all.granger.cost_per_prevented) : '–'],
      ] : []),
    ] as [string, string, string, string?][] : []),
    ...(g.unexplained_links ? [[`Unexplained links flagged: ${g.unexplained_links.flags} in ${g.unexplained_links.systems_with_a_flag} systems`,
      `${g.unexplained_links.truly_related} truly related`, '–'] as [string, string, string]] : []),
    [`No single lever can fix it (${g.unfixable_by_one_lever.n}): said so instead of guessing`, String(g.unfixable_by_one_lever.causal_abstained), '–'],
  ]
  const hard = q.data.hard as null | {
    n_systems: number; engine_errors: number
    blocks: { seed: number; n: number; errors: number; ancestral_precision: number; recall: number; causal_prevented: number; ml_prevented: number; causal_minutes_avoided: number; ml_minutes_avoided: number }[]
    ci95: { causal_prevented: number[]; ml_prevented: number[]; difference: number[]; ancestral_precision: number[] }
    discovery: { ancestral_precision: number; recall: number }
    closed_loop: Record<'all', { causal: Loop; ml: Loop; granger?: Loop }>
    by_trait: Record<string, { with?: { n: number; causal_prevented: number; ml_prevented: number; ancestral_precision: number }; without?: { n: number; causal_prevented: number; ml_prevented: number; ancestral_precision: number } }>
  }
  const drift = q.data.drift as null | {
    window_steps: number
    random: { rewired_runs: number; detected: number; control_runs: number; control_runs_with_false_alarm: number }
    domains: { rewired_runs: number; detected: number; control_runs: number; control_runs_with_false_alarm: number; real_links_the_graph_had_missed?: number }
  }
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
            Engine crashes: {g.engine_errors ?? 0}.{hasGranger && ' The Granger baseline moves its lever by the full allowed step every time, so it prevents more here at a higher cost per incident; the engine looks for the smallest change.'}
          </p>
          <table className="num mt-4 w-full border-collapse text-left">
            <thead><tr className="border-b border-ink text-sm"><th className="py-2 font-medium">Measure</th>
              <th className="py-2 font-medium text-cause">Causal engine</th><th className="py-2 font-medium text-ink-2">ML model</th>
              {hasGranger && <th className="py-2 font-medium text-ink-2">Granger root cause</th>}</tr></thead>
            <tbody>{genRows.map(([k, x, y, z]) => (
              <tr key={k} className="border-b border-rule"><td className="py-2 font-sans">{k}</td><td className="py-2 text-lg">{x}</td><td className="py-2 text-lg text-ink-2">{y}</td>
                {hasGranger && <td className="py-2 text-lg text-ink-2">{z ?? '–'}</td>}</tr>
            ))}
            </tbody>
          </table>
          <p className="mt-2 text-sm text-ink-2">Reproduce: <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.generalization --n {g.n_systems} --seed {g.params.seed}</code></p>
        </section>
      )}
      {hard && (
        <section className="mt-10" aria-label="Harder data">
          <h2 className="text-2xl">Harder data, from a second generator</h2>
          <p className="mt-2 max-w-[70ch] text-ink-2">
            {hard.n_systems} systems from a generator written separately from the first one and from the engine. Each has a
            random mix of heavy-tailed noise, effects that only act together or above a level, delays up to 5 steps,
            feedback loops, a change of behaviour half-way through history, values from thousandths to millions, missing
            data and outages, and 30-second or hourly steps. Three blocks of seeds, so the spread shows. Engine crashes: {hard.engine_errors}.
          </p>
          <table className="num mt-4 w-full border-collapse text-left">
            <thead><tr className="border-b border-ink text-sm">
              <th className="py-2 font-medium">Seeds</th><th className="py-2 font-medium">Systems</th>
              <th className="py-2 font-medium">Links found that are real</th><th className="py-2 font-medium">True links found</th>
              <th className="py-2 font-medium text-cause">Causal engine: prevented</th><th className="py-2 font-medium text-ink-2">ML model: prevented</th>
            </tr></thead>
            <tbody>{hard.blocks.map((b) => (
              <tr key={b.seed} className="border-b border-rule"><td className="py-2">{b.seed}</td><td className="py-2">{b.n}</td>
                <td className="py-2">{p0(b.ancestral_precision)}</td><td className="py-2">{p0(b.recall)}</td>
                <td className="py-2 text-lg">{p0(b.causal_prevented)}</td><td className="py-2 text-lg text-ink-2">{p0(b.ml_prevented)}</td></tr>
            ))}
              <tr className="border-b border-ink"><td className="py-2 font-sans font-medium">All</td><td className="py-2">{hard.n_systems}</td>
                <td className="py-2">{p0(hard.discovery.ancestral_precision)}</td><td className="py-2">{p0(hard.discovery.recall)}</td>
                <td className="py-2 text-lg">{p0(hard.closed_loop.all.causal?.prevented)}</td><td className="py-2 text-lg text-ink-2">{p0(hard.closed_loop.all.ml?.prevented)}</td></tr>
            </tbody>
          </table>
          <p className="mt-2 max-w-[70ch] text-sm">
            With 95% confidence, the engine prevents {p0(hard.ci95.causal_prevented[0])} to {p0(hard.ci95.causal_prevented[1])} of
            these incidents and the ML model {p0(hard.ci95.ml_prevented[0])} to {p0(hard.ci95.ml_prevented[1])}; the engine&rsquo;s
            lead is {p0(hard.ci95.difference[0])} to {p0(hard.ci95.difference[1])} points. Prevented means the closed loop
            (two attempts, learning in between) on every incident, including those no single lever can fix.
          </p>
          <table className="num mt-4 w-full border-collapse text-left text-sm">
            <thead><tr className="border-b border-ink"><th className="py-2 font-medium">Complication</th><th className="py-2 font-medium">Systems with it</th>
              <th className="py-2 font-medium text-cause">Causal prevented, with / without</th><th className="py-2 font-medium text-ink-2">ML prevented, with / without</th></tr></thead>
            <tbody>{Object.entries(hard.by_trait).filter(([, v]) => v.with && v.without).map(([t, v]) => (
              <tr key={t} className="border-b border-rule"><td className="py-2 font-sans">{TRAITS[t] ?? t}</td><td className="py-2">{v.with!.n}</td>
                <td className="py-2">{p0(v.with!.causal_prevented)} / {p0(v.without!.causal_prevented)}</td>
                <td className="py-2 text-ink-2">{p0(v.with!.ml_prevented)} / {p0(v.without!.ml_prevented)}</td></tr>
            ))}</tbody>
          </table>
          <p className="mt-2 text-sm text-ink-2">Reproduce: <code className="bg-sheet px-1">uv run python -m causaltwin.evaluate.generalization --generator hard --n 20 --seed 5000</code> (and 6000, 7000)</p>
        </section>
      )}
      {drift && (
        <section className="mt-10" aria-label="Noticing a changed system">
          <h2 className="text-2xl">Noticing when the system changes</h2>
          <p className="mt-2 max-w-[70ch]">
            A new cause-and-effect link is switched on and the system runs {Math.round(drift.window_steps / 60)} more hours.
            On invented systems the twin found the new link in {drift.random.detected} of {drift.random.rewired_runs} runs, and
            reported a link that was not there in {drift.random.control_runs_with_false_alarm} of {drift.random.control_runs} runs
            where nothing changed. On the demo systems: the cloud change was found in {drift.domains.detected} of
            {' '}{drift.domains.rewired_runs} runs, and {drift.domains.control_runs_with_false_alarm} of {drift.domains.control_runs} unchanged
            runs (cloud and factory) reported a false link.
            {drift.domains.real_links_the_graph_had_missed ? ` It also caught ${drift.domains.real_links_the_graph_had_missed} real links the first graph had missed.` : ''}
          </p>
          <p className="mt-2 text-sm text-ink-2">Reproduce: <code className="bg-sheet px-1">uv run python ../scripts/measure_drift.py --n 30</code></p>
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
