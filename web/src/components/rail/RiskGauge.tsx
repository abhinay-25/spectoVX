import { useApp } from '../../state/store'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'

const TARGET = 0.2
const R = 70

function arc(from: number, to: number) {
  const a0 = Math.PI * (1 - from), a1 = Math.PI * (1 - to)
  const p = (a: number) => `${R * Math.cos(a)},${-R * Math.sin(a)}`
  return `M${p(a0)} A${R},${R} 0 0 1 ${p(a1)}`
}

/** Failure risk for the next horizon. Red only above the target line. */
export function RiskGauge() {
  const risk = useApp((s) => s.risk)
  const systemId = useApp((s) => s.systemId)
  const spec = useQuery({ queryKey: ['spec', systemId], queryFn: () => api.spec(systemId) })
  const what = (spec.data?.failure.label ?? 'failure').toLowerCase()
  const r = risk?.risk ?? null
  const over = r !== null && r > TARGET
  return (
    <section aria-label="Failure risk" className="pb-4">
      <h2 className="text-sm text-ink-2">Failure risk</h2>
      <div className="flex items-end gap-4">
        <svg width={160} height={88} viewBox="-80 -78 160 88" role="img"
          aria-label={r === null ? 'Failure risk not known yet' : `Failure risk ${Math.round(r * 100)} percent`}>
          <path d={arc(0, 1)} fill="none" stroke="var(--color-rule)" strokeWidth={10} />
          {r !== null && r > 0 && (
            <path d={arc(0, Math.min(r, 1))} fill="none" strokeWidth={10}
              stroke={over ? 'var(--color-risk)' : 'var(--color-ink-2)'} style={{ transition: 'all 300ms ease-out' }} />
          )}
          <line x1={R * Math.cos(Math.PI * (1 - TARGET)) * 0.82} y1={-R * Math.sin(Math.PI * (1 - TARGET)) * 0.82}
            x2={R * Math.cos(Math.PI * (1 - TARGET)) * 1.12} y2={-R * Math.sin(Math.PI * (1 - TARGET)) * 1.12}
            stroke="var(--color-ink)" strokeWidth={1.5} />
          <text x={0} y={-4} textAnchor="middle" className="num" fontSize={34}
            fill={over ? 'var(--color-risk)' : 'var(--color-ink)'}>{r === null ? '–' : `${Math.round(r * 100)}%`}</text>
        </svg>
        <p className="mb-2 text-sm text-ink-2">
          chance of {what}<br />in the next {risk?.horizon_steps ?? spec.data?.failure.horizon_steps ?? 15} min.<br />Target: under {TARGET * 100}%.
        </p>
      </div>
    </section>
  )
}
