import { useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api, ApiError, MODE } from '../api/client'
import { columnStats, guessStep, num, parseCsv, toId, unitOf, type ColumnStats, type Table } from '../lib/csv'
import { fmt, pct } from '../lib/format'
import { useApp } from '../state/store'

type Role = 'measured' | 'controllable' | 'exogenous' | 'event' | 'ignore'
interface Col { role: Role; lo: string; hi: string; cost: string; hint: string }
interface Cond { col: number; op: '>' | '<'; value: string }

const ROLES: [Role, string][] = [
  ['measured', 'Measured'],
  ['controllable', 'A lever you can change'],
  ['exogenous', 'Outside your control'],
  ['event', 'Event (0 or 1)'],
  ['ignore', 'Ignore'],
]
const EXAMPLE = 'example-machine-history.csv'

function guess(s: ColumnStats, rows: number): Col {
  const base = { lo: String(s.min), hi: String(s.max), cost: '1', hint: '' }
  if (s.numericShare < 0.5) return { ...base, role: 'ignore', hint: 'not numbers' }
  if (s.binary) return { ...base, role: 'event', hint: 'only 0 and 1' }
  if (s.distinct >= 2 && s.changes < 0.1 * rows) return { ...base, role: 'controllable', hint: `changes rarely (${s.changes} times), like a setting` }
  return { ...base, role: 'measured' }
}

const field = 'border border-rule bg-sheet px-2 py-1 text-sm rounded-[var(--radius-ctl)] focus-visible:outline-2 focus-visible:outline-cause'

/** Bring your own data: a CSV becomes a system spec in a few choices, then the engine learns it live. */
export function YourData() {
  const qc = useQueryClient()
  const enterUpload = useApp((s) => s.enterUpload)
  const [fileName, setFileName] = useState<string | null>(null)
  const [table, setTable] = useState<Table | null>(null)
  const [cols, setCols] = useState<Col[]>([])
  const [conds, setConds] = useState<Cond[]>([])
  const [name, setName] = useState('My system')
  const [step, setStep] = useState('1min')
  const [maxLag, setMaxLag] = useState('3')
  const [horizon, setHorizon] = useState('15')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<{ message: string; hint?: string | null } | null>(null)
  const [example, setExample] = useState(false)
  const [eventLog, setEventLog] = useState<{ name: string; text: string; events: string[]; rows: number } | null>(null)

  const stats = useMemo(() => (table ? columnStats(table) : []), [table])
  const timeCol = stats.findIndex((s) => s.isTime)

  const load = (text: string, fname: string, isExample = false) => {
    const t = parseCsv(text)
    const st = columnStats(t)
    setTable(t)
    setFileName(fname)
    setError(null)
    setExample(isExample)
    setCols(st.map((s) => guess(s, t.rows.length)))
    const tc = st.findIndex((s) => s.isTime)
    setStep(guessStep(t, tc) ?? '1min')
    setName(fname.replace(/\.(csv|tsv|txt)$/i, '').replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase()))
    if (isExample) {
      // the limits, ranges and costs from specs/factory_cell.yaml; change them freely
      const at = (label: string) => st.findIndex((s) => s.name.startsWith(label))
      setConds([{ col: at('Spindle temperature'), op: '>', value: '78' }, { col: at('Vibration'), op: '>', value: '7.1' }])
      setCols((cs) => cs.map((c, j) => {
        const n = st[j].name
        if (n.startsWith('Spindle speed')) return { ...c, lo: '3000', hi: '12000', cost: '0.4' }
        if (n.startsWith('Feed rate')) return { ...c, lo: '0.05', hi: '0.4', cost: '2' }
        if (n.startsWith('Coolant flow')) return { ...c, lo: '4', hi: '30', cost: '0.25' }
        return c
      }))
      setName('Machining cell')
    } else {
      setConds([])
    }
  }
  const pickFile = (f: File | undefined) => {
    if (!f) return
    f.text().then((t) => load(t, f.name)).catch(() => setError({ message: 'Could not read that file.' }))
  }
  const pickLog = (f: File | undefined) => {
    if (!f) return
    f.text().then((t) => {
      const lt = parseCsv(t)
      const h = lt.header.map((x) => x.trim().toLowerCase())
      const ec = h.findIndex((x) => ['event', 'events', 'name', 'type', 'kind'].includes(x))
      const col = ec >= 0 ? ec : Math.min(1, lt.header.length - 1)
      const events = [...new Set(lt.rows.map((r) => (r[col] ?? '').trim()).filter(Boolean))].slice(0, 30)
      if (!h.some((x) => ['time', 'timestamp', 'date', 'datetime', 'ts'].includes(x)) || !events.length) {
        setError({ message: 'An event log needs a time column and an event column.', hint: 'Two columns: time, event.' })
        return
      }
      setEventLog({ name: f.name, text: t, events, rows: lt.rows.length })
    }).catch(() => setError({ message: 'Could not read that file.' }))
  }
  const useExample = async () => {
    const res = await fetch(`${import.meta.env.BASE_URL}${EXAMPLE}`)
    load(await res.text(), EXAMPLE, true)
  }

  const failingShare = useMemo(() => {
    if (!table || !conds.length) return null
    const ok = conds.filter((c) => c.col >= 0 && Number.isFinite(num(c.value)))
    if (!ok.length) return null
    let n = 0, hit = 0
    for (const r of table.rows) {
      n++
      if (ok.some((c) => { const x = num(r[c.col]); return c.op === '>' ? x > num(c.value) : x < num(c.value) })) hit++
    }
    return { share: hit / Math.max(n, 1), hit, n }
  }, [table, conds])

  const problems = useMemo(() => {
    const p: string[] = []
    if (!table) return p
    if (!cols.some((c) => c.role === 'controllable')) p.push('Mark at least one column as a lever you can change.')
    if (!conds.some((c) => c.col >= 0 && Number.isFinite(num(c.value)))) p.push('Say when the system counts as failing.')
    cols.forEach((c, j) => {
      if (c.role === 'controllable' && !(num(c.lo) < num(c.hi))) p.push(`${stats[j].name}: the lowest setting must be below the highest.`)
    })
    if (failingShare && failingShare.hit === 0) p.push('With this rule the history never fails, so there is nothing to learn about failure. Check the limit.')
    return p
  }, [table, cols, conds, stats, failingShare])

  const learn = async () => {
    if (!table) return
    setBusy('Sending the data')
    setError(null)
    try {
      const taken = new Set<string>(['time'])
      const ids = stats.map((s, j) => (j === timeCol || cols[j].role === 'ignore' ? '' : toId(unitOf(s.name).label, taken)))
      const keep = stats.map((_, j) => j).filter((j) => ids[j])
      const variables = keep.filter((j) => cols[j].role !== 'event').map((j) => {
        const { label, unit } = unitOf(stats[j].name)
        const v: Record<string, unknown> = { id: ids[j], label, unit, role: cols[j].role }
        if (cols[j].role === 'controllable') {
          v.bounds = [num(cols[j].lo), num(cols[j].hi)]
          v.cost_per_unit = num(cols[j].cost) || 1
        }
        return v
      })
      const events = keep.filter((j) => cols[j].role === 'event').map((j) => ({ id: ids[j], label: stats[j].name, effect_window: 10 }))
      for (const ev of eventLog?.events ?? []) {   // events from the log: the server places them on the grid
        if (!events.some((e) => e.label.toLowerCase() === ev.toLowerCase())) events.push({ id: toId(ev, taken), label: ev, effect_window: 10 })
      }
      const anyOf = conds.filter((c) => c.col >= 0 && ids[c.col] && Number.isFinite(num(c.value)))
        .map((c) => ({ var: ids[c.col], op: c.op, value: num(c.value) }))
      const systemId = toId(name, new Set()) + '_data'
      const spec = {
        id: systemId, name, description: `Uploaded from ${fileName}`, time_step: step, variables, events,
        failure: { label: 'Failing', any_of: anyOf, horizon_steps: Math.max(1, Number(horizon) || 15) },
        rules: { max_lag: Math.min(30, Math.max(1, Number(maxLag) || 3)) },
      }
      const header = [...(timeCol >= 0 ? ['time'] : []), ...keep.map((j) => ids[j])]
      const lines = table.rows.map((r) => [...(timeCol >= 0 ? [r[timeCol]] : []), ...keep.map((j) => r[j] ?? '')]
        .map((c) => (/[",\n]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c)).join(','))
      const csv = [header.join(','), ...lines].join('\n')
      await api.createSystem(spec)
      setBusy('Cleaning the data and starting to learn')
      const up = await api.upload(systemId, csv, eventLog?.text)
      qc.invalidateQueries({ queryKey: ['spec', systemId] })
      enterUpload(systemId, up.session_id, { name, rows: up.rows, warnings: up.warnings })
    } catch (e) {
      const b = e instanceof ApiError ? e.body : null
      setError({ message: b?.message ?? (e as Error).message, hint: b?.hint })
    } finally {
      setBusy(null)
    }
  }

  const setCol = (j: number, patch: Partial<Col>) => setCols((cs) => cs.map((c, k) => (k === j ? { ...c, ...patch } : c)))
  const setCond = (k: number, patch: Partial<Cond>) => setConds((cs) => cs.map((c, i) => (i === k ? { ...c, ...patch } : c)))
  const numericCols = stats.map((s, j) => ({ s, j })).filter(({ s, j }) => j !== timeCol && s.numericShare >= 0.5)

  return (
    <main className="mx-auto w-full max-w-[1100px] overflow-y-auto p-8">
      <h2 className="text-2xl">Learn from your own data</h2>
      <p className="mt-2 max-w-[70ch] text-ink-2">
        A history of your system as a CSV: one row per time step, one column per reading or setting. Say which columns
        you can change and when the system counts as failing. The engine finds what causes what, and which change fixes it.
      </p>

      <section aria-label="Choose a file" className="mt-6">
        <label
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); pickFile(e.dataTransfer.files[0]) }}
          className="flex cursor-pointer flex-col items-start gap-1 border border-dashed border-ink-2 bg-sheet px-5 py-6 hover:border-ink">
          <span className="text-lg">{fileName ? fileName : 'Drop a CSV here, or choose one'}</span>
          <span className="text-sm text-ink-2">
            {table ? `${table.rows.length} rows, ${table.header.length} columns${timeCol >= 0 ? `, time in “${stats[timeCol].name}”, one row every ${step}` : ', no time column (rows taken as consecutive steps)'}`
              : 'Comma, semicolon or tab separated, with a header row.'}
          </span>
          <input type="file" accept=".csv,.tsv,.txt,text/csv" className="sr-only" onChange={(e) => pickFile(e.target.files?.[0])} />
        </label>
        <button type="button" onClick={useExample} className="mt-2 text-sm underline underline-offset-2">
          Use an example: a CNC machine during a coolant pump failure
        </button>
        {table && timeCol >= 0 && (
          <label className="mt-3 flex cursor-pointer flex-col items-start gap-0.5 border border-dashed border-rule bg-sheet px-5 py-3 hover:border-ink-2">
            <span>{eventLog ? `Event log: ${eventLog.name}` : 'Add an event log (optional)'}</span>
            <span className="text-sm text-ink-2">
              {eventLog ? `${eventLog.rows} events of ${eventLog.events.length} kinds: ${eventLog.events.slice(0, 6).join(', ')}${eventLog.events.length > 6 ? '…' : ''}`
                : 'Deploys, alarms, shift changes: two columns, time and event, at any moments. They are placed on the readings’ time grid.'}
            </span>
            <input type="file" accept=".csv,.tsv,.txt,text/csv" className="sr-only" onChange={(e) => pickLog(e.target.files?.[0])} />
          </label>
        )}
      </section>

      {table && (
        <>
          <section aria-label="Columns" className="mt-8">
            <h3 className="text-lg">What is each column?</h3>
            <table className="mt-3 w-full border-collapse text-left text-sm">
              <thead><tr className="border-b border-ink">
                <th className="py-2 font-medium">Column</th><th className="py-2 font-medium">In this history</th>
                <th className="py-2 font-medium">What it is</th><th className="py-2 font-medium">Allowed settings and cost per unit</th>
              </tr></thead>
              <tbody>{stats.map((s, j) => (
                <tr key={s.name + j} className="border-b border-rule align-top">
                  <td className="py-2 pr-3">{s.name}</td>
                  <td className="num py-2 pr-3 text-ink-2">
                    {j === timeCol ? 'timestamps' : s.numericShare < 0.5 ? 'not numbers' : `${fmt(s.min)} to ${fmt(s.max)}, changes ${s.changes} times`}
                  </td>
                  <td className="py-2 pr-3">
                    {j === timeCol ? <span className="text-ink-2">Time</span> : (
                      <>
                        <select aria-label={`What ${s.name} is`} value={cols[j].role} className={field}
                          onChange={(e) => setCol(j, { role: e.target.value as Role, hint: '' })}>
                          {ROLES.map(([r, l]) => <option key={r} value={r}>{l}</option>)}
                        </select>
                        {cols[j].hint && <div className="mt-1 text-ink-2">Guessed: {cols[j].hint}</div>}
                      </>
                    )}
                  </td>
                  <td className="py-2">
                    {cols[j]?.role === 'controllable' && (
                      <span className="flex flex-wrap items-center gap-1.5">
                        <input aria-label={`${s.name} lowest`} className={`${field} num w-20`} value={cols[j].lo} onChange={(e) => setCol(j, { lo: e.target.value })} />
                        <span className="text-ink-2">to</span>
                        <input aria-label={`${s.name} highest`} className={`${field} num w-20`} value={cols[j].hi} onChange={(e) => setCol(j, { hi: e.target.value })} />
                        <span className="ml-2 text-ink-2">cost</span>
                        <input aria-label={`${s.name} cost per unit`} className={`${field} num w-16`} value={cols[j].cost} onChange={(e) => setCol(j, { cost: e.target.value })} />
                      </span>
                    )}
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </section>

          <section aria-label="Failure rule" className="mt-8">
            <h3 className="text-lg">When is it failing?</h3>
            <div className="mt-3 space-y-2">
              {conds.map((c, k) => (
                <div key={k} className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="w-8 text-ink-2">{k === 0 ? 'When' : 'or'}</span>
                  <select aria-label="Column" className={field} value={c.col} onChange={(e) => setCond(k, { col: Number(e.target.value) })}>
                    <option value={-1}>choose a column</option>
                    {numericCols.map(({ s, j }) => <option key={j} value={j}>{s.name}</option>)}
                  </select>
                  <select aria-label="Direction" className={field} value={c.op} onChange={(e) => setCond(k, { op: e.target.value as '>' | '<' })}>
                    <option value=">">is above</option><option value="<">is below</option>
                  </select>
                  <input aria-label="Limit" className={`${field} num w-24`} value={c.value} onChange={(e) => setCond(k, { value: e.target.value })} />
                  <button type="button" className="text-ink-2 underline underline-offset-2" onClick={() => setConds((cs) => cs.filter((_, i) => i !== k))}>Remove</button>
                </div>
              ))}
              <button type="button" className="text-sm underline underline-offset-2" onClick={() => setConds((cs) => [...cs, { col: -1, op: '>', value: '' }])}>
                {conds.length ? 'Add another condition' : 'Add a condition'}
              </button>
              {failingShare && (
                <p className="num text-sm text-ink-2">
                  By this rule the history was failing in {pct(failingShare.share, 1)} of rows ({failingShare.hit} of {failingShare.n}).
                </p>
              )}
              {example && <p className="text-sm text-ink-2">Example limits and costs are filled in; change them freely.</p>}
            </div>
          </section>

          <section aria-label="Settings" className="mt-8">
            <h3 className="text-lg">A few settings</h3>
            <div className="mt-3 grid max-w-[640px] grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 text-sm">
              <label htmlFor="yd-name">Name of the system</label><input id="yd-name" className={`${field} w-56`} value={name} onChange={(e) => setName(e.target.value)} />
              <label htmlFor="yd-step">One row every</label><input id="yd-step" className={`${field} num w-24`} value={step} onChange={(e) => setStep(e.target.value)} />
              <label htmlFor="yd-lag">Longest delay between cause and effect, in rows</label><input id="yd-lag" className={`${field} num w-24`} value={maxLag} onChange={(e) => setMaxLag(e.target.value)} />
              <label htmlFor="yd-h">Warn about failures up to this many rows ahead</label><input id="yd-h" className={`${field} num w-24`} value={horizon} onChange={(e) => setHorizon(e.target.value)} />
            </div>
          </section>

          <section aria-label="Learn" className="mt-8 border-t border-rule pt-5">
            {problems.length > 0 && <ul className="mb-3 list-disc pl-5 text-sm">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            {error && (
              <div className="mb-3 border-l-2 border-risk pl-3 text-sm" role="alert">
                <p className="text-risk">{error.message}</p>
                {error.hint && <p className="text-ink-2">{error.hint}</p>}
              </div>
            )}
            <button type="button" onClick={learn} disabled={problems.length > 0 || busy !== null || MODE !== 'live'}
              className="rounded-[var(--radius-ctl)] bg-ink px-4 py-2 text-sm text-sheet disabled:opacity-50">
              {busy ?? 'Learn from this data'}
            </button>
            {MODE !== 'live' && (
              <p className="mt-2 text-sm text-ink-2">
                This page is a recorded session. Learning from new data needs the engine running: see “Run it” in the README.
              </p>
            )}
          </section>
        </>
      )}
    </main>
  )
}
