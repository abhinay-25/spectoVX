import { Handle, Position, type NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { fmt } from '../../lib/format'

export type BubbleData = {
  label: string
  role: string
  unit: string
  value?: number
  dim?: boolean
  emphasis?: 'path' | 'act' | 'risk' | null
  riskLevel?: number
  shift?: { before: number; after: number; moved: boolean }   // forecast under the what-if or the fix
}

const R = 30
const hidden = { opacity: 0, width: 1, height: 1, minWidth: 1, minHeight: 1, border: 0 }

const SHORT_UNITS: Record<string, string> = { connections: 'conn', 'req/s': 'req/s', pods: 'pods' }

function Shell({ data, children, size = 66 }: { data: BubbleData; children: React.ReactNode; size?: number }) {
  return (
    <div className="relative" style={{ width: size, height: size, opacity: data.dim ? 0.28 : 1, transition: 'opacity 160ms' }}>
      <Handle type="target" position={Position.Left} style={hidden} />
      {children}
      {data.shift && (
        <div className={`num absolute bottom-full left-1/2 mb-0.5 -translate-x-1/2 text-[11px] leading-none whitespace-nowrap ${data.shift.moved ? 'text-act-ink' : 'text-ink-2'}`}
          data-testid="node-shift">
          <span className="bg-sheet px-0.5">
            {data.shift.moved ? `${data.shift.after > data.shift.before ? '▲' : '▼'} ${fmt(data.shift.after, data.unit === 'ratio' ? 'ratio' : '')}` : 'no change'}
          </span>
        </div>
      )}
      <div className={`absolute top-full left-1/2 mt-0.5 -translate-x-1/2 text-center text-xs leading-tight text-ink ${data.role === "failure" ? "w-[72px]" : "w-[110px]"}`}>
        <span className="bg-sheet px-0.5">{data.label}</span>
      </div>
      <Handle type="source" position={Position.Right} style={hidden} />
    </div>
  )
}

/** P&ID-style instrument bubble. Controllable: bar through the middle. Exogenous: double ring. */
export const Bubble = memo(function Bubble({ data }: NodeProps) {
  const d = data as BubbleData
  const stroke = d.emphasis === 'act' ? 'var(--color-act)' : d.emphasis === 'path' ? 'var(--color-cause)' : 'var(--color-ink)'
  const sw = d.emphasis ? 2.25 : 1.5
  const value = d.value === undefined ? '–' : fmt(d.value, d.unit === 'ratio' ? 'ratio' : '')
  const unit = d.unit === 'ratio' ? '' : SHORT_UNITS[d.unit] ?? d.unit
  return (
    <Shell data={d}>
      <svg width={R * 2 + 6} height={R * 2 + 6} viewBox={`${-R - 3} ${-R - 3} ${R * 2 + 6} ${R * 2 + 6}`} aria-hidden
        style={{ display: 'block' }}>
        {d.role === 'hidden' ? (
          <circle r={R} fill="url(#hatch)" stroke="var(--color-ink-2)" strokeWidth={1.25} strokeDasharray="4 3" />
        ) : (
          <circle r={R} fill="var(--color-sheet)" stroke={stroke} strokeWidth={sw} />
        )}
        {d.role === 'exogenous' && <circle r={R - 4} fill="none" stroke={stroke} strokeWidth={1} />}
        {d.role === 'controllable' && <line x1={-R} x2={R} y1={0} y2={0} stroke={stroke} strokeWidth={1} />}
        {d.role !== 'hidden' && (
          <>
            <text y={d.role === 'controllable' ? -6 : 3} textAnchor="middle" className="num" fontSize={15} fill="var(--color-ink)">{value}</text>
            {unit && <text y={d.role === 'controllable' ? 14 : 17} textAnchor="middle" fontSize={10} fill="var(--color-ink-2)">{unit}</text>}
          </>
        )}
      </svg>
    </Shell>
  )
})

/** Events: a small flag (they happen at a moment, they are not levels). */
export const EventNode = memo(function EventNode({ data }: NodeProps) {
  const d = data as BubbleData
  return (
    <div className="relative size-[30px]" style={{ opacity: d.dim ? 0.28 : 1 }}>
      <Handle type="target" position={Position.Left} style={hidden} />
      <svg width={30} height={30} viewBox="-15 -15 30 30" aria-hidden style={{ display: 'block' }}>
        <rect x={-10} y={-10} width={20} height={20} transform="rotate(45)"
          fill={d.value ? 'var(--color-ink)' : 'var(--color-sheet)'}
          stroke={d.value ? 'var(--color-ink)' : 'var(--color-ink-2)'} strokeWidth={1.25} />
      </svg>
      <div className="absolute top-full left-0 mt-0.5 w-[96px] text-left text-xs leading-tight text-ink-2">
        <span className="bg-sheet px-0.5">{d.label}</span>
      </div>
      <Handle type="source" position={Position.Right} style={hidden} />
    </div>
  )
})

/** Failure: a square, the only red thing on the sheet. Fill rises with risk. */
export const FailureNode = memo(function FailureNode({ data }: NodeProps) {
  const d = data as BubbleData
  const r = Math.max(0, Math.min(1, d.riskLevel ?? 0))
  return (
    <Shell data={d}>
      <svg width={66} height={66} viewBox="0 0 66 66" aria-hidden style={{ display: 'block' }}>
        <rect x={3} y={3} width={60} height={60} fill="var(--color-sheet)" stroke="var(--color-risk)" strokeWidth={2} />
        <rect x={3} y={3 + 60 * (1 - r)} width={60} height={60 * r} fill="var(--color-risk)" opacity={0.16}
          style={{ transition: 'all 400ms ease-out' }} />
        <text x={33} y={39} textAnchor="middle" className="num" fontSize={17} fill="var(--color-risk)">{Math.round(r * 100)}%</text>
      </svg>
    </Shell>
  )
})

