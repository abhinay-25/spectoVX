export const pct = (x: number | null | undefined, digits = 0) =>
  x === null || x === undefined || Number.isNaN(x) ? '–' : `${(x * 100).toFixed(digits)}%`

export function fmt(value: number, unit = ''): string {
  const v = Math.abs(value) >= 100 ? Math.round(value).toString()
    : Math.abs(value) >= 10 ? value.toFixed(0)
    : value.toFixed(value % 1 === 0 ? 0 : 2)
  if (!unit) return v
  if (unit === 'ratio') return pct(value)
  if (unit === '%') return `${v}%`
  return `${v} ${unit}`
}

export const clockTime = (iso: string) => iso.slice(11, 16)

/** A number of spec time steps as plain time: (15, "1min") gives "15 min", (12, "1h") gives "12 h". */
export function stepsAsTime(steps: number, timeStep = '1min'): string {
  const m = timeStep.trim().match(/^(\d+(?:\.\d+)?)\s*(s|sec|min|m|h|d)$/i)
  if (!m) return `${steps} steps`
  const unit = m[2].toLowerCase()
  const sec = steps * Number(m[1]) * (unit.startsWith('s') ? 1 : unit === 'h' ? 3600 : unit === 'd' ? 86400 : 60)
  if (sec % 86400 === 0 && sec >= 86400) return `${sec / 86400} d`
  if (sec % 3600 === 0 && sec >= 3600) return `${sec / 3600} h`
  const one = (x: number) => (Math.round(x * 10) / 10).toString()
  if (sec >= 2 * 86400) return `${one(sec / 86400)} d`   // long spans need not be exact
  if (sec >= 2 * 3600) return `${one(sec / 3600)} h`
  if (sec % 60 === 0) return `${sec / 60} min`
  return `${sec} s`
}

/** Lower-case a label for use mid-sentence, keeping acronyms: "DB pool size" -> "DB pool size", "Cache TTL" -> "cache TTL". */
export function lc(label: string): string {
  return label.split(' ').map((w) => (w.length > 1 && w === w.toUpperCase() ? w : w.toLowerCase())).join(' ')
}
