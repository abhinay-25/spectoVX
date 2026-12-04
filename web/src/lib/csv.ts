/**
 * Just enough CSV handling to build a spec in the browser: separator detection, quoted fields, per-column
 * statistics and a sampling-step guess. The server cleans the data again (ingest.py); this only drives the form.
 */
export interface Table { sep: string; header: string[]; rows: string[][] }

export interface ColumnStats {
  name: string
  numericShare: number      // share of non-empty cells that read as numbers
  min: number; max: number
  distinct: number          // capped at 50
  changes: number           // how many times the value changes from one row to the next
  binary: boolean           // only 0 and 1
  isTime: boolean
}

const TIME_NAMES = ['time', 'timestamp', 'date', 'datetime', 'ts', 'time_stamp']

export function parseCsv(text: string): Table {
  const first = text.slice(0, 8192).split(/\r?\n/)[0] ?? ''
  const sep = [',', ';', '\t'].reduce((a, b) => (first.split(b).length > first.split(a).length ? b : a))
  const rows: string[][] = []
  let row: string[] = [], cell = '', quoted = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++ }
      else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === sep) { row.push(cell); cell = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      row.push(cell); cell = ''
      if (row.some((c) => c.trim() !== '')) rows.push(row)
      row = []
    } else cell += ch
  }
  if (cell !== '' || row.length) { row.push(cell); if (row.some((c) => c.trim() !== '')) rows.push(row) }
  const header = (rows.shift() ?? []).map((h) => h.trim())
  return { sep, header, rows }
}

export const num = (s: string | undefined) => {
  if (s === undefined) return NaN
  const t = s.trim().replace(/,/g, '')
  return t === '' ? NaN : Number(t)
}

export function columnStats(t: Table): ColumnStats[] {
  return t.header.map((name, j) => {
    let n = 0, ok = 0, min = Infinity, max = -Infinity, changes = 0, prev = NaN, binary = true
    const seen = new Set<number>()
    let dates = 0
    for (const r of t.rows) {
      const raw = r[j]
      if (raw === undefined || raw.trim() === '') continue
      n++
      const x = num(raw)
      if (Number.isFinite(x)) {
        ok++
        if (x < min) min = x
        if (x > max) max = x
        if (seen.size < 50) seen.add(x)
        if (x !== 0 && x !== 1) binary = false
        if (Number.isFinite(prev) && x !== prev) changes++
        prev = x
      } else if (!Number.isNaN(Date.parse(raw))) dates++
    }
    const isTime = TIME_NAMES.includes(name.toLowerCase()) || (j === 0 && n > 0 && dates / n > 0.95)
    return { name, numericShare: n ? ok / n : 0, min, max, distinct: seen.size, changes, binary: binary && ok > 0, isTime }
  })
}

/** The usual spacing between timestamps, as a spec time_step ("30s", "1min", "1h"), or null without timestamps. */
export function guessStep(t: Table, timeCol: number): string | null {
  if (timeCol < 0) return null
  const ms: number[] = []
  let prev = NaN
  for (const r of t.rows.slice(0, 2000)) {
    const x = Date.parse(r[timeCol])
    if (Number.isFinite(prev) && Number.isFinite(x) && x > prev) ms.push(x - prev)
    prev = x
  }
  if (!ms.length) return null
  ms.sort((a, b) => a - b)
  const m = ms[Math.floor(ms.length / 2)]
  if (m % 3_600_000 === 0) return `${m / 3_600_000}h`
  if (m % 60_000 === 0) return `${m / 60_000}min`
  return `${Math.max(1, Math.round(m / 1000))}s`
}

/** A spec id from a column name: "Spindle temperature (°C)" becomes "spindle_temperature_c". */
export function toId(name: string, taken: Set<string>): string {
  let id = name.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
  if (!id || !/^[a-z]/.test(id)) id = 'v_' + (id || 'column')
  let out = id, k = 2
  while (taken.has(out)) out = `${id}_${k++}`
  taken.add(out)
  return out
}

/** The unit written in brackets at the end of a column name, if any: "Vibration (mm/s)" gives "mm/s". */
export function unitOf(name: string): { label: string; unit: string } {
  const m = name.match(/^(.*?)\s*\(([^)]{1,12})\)\s*$/)
  return m ? { label: m[1], unit: m[2] } : { label: name, unit: '' }
}
