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
