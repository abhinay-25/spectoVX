import { stepsAsTime } from '../../lib/format'
import { BaseEdge, EdgeLabelRenderer, getBezierPath, getSmoothStepPath, type EdgeProps } from '@xyflow/react'
import { memo, useEffect, useRef } from 'react'

export type Pulse = { start: number; delay: number; duration: number; stopAt?: number; reduced?: boolean }

export type LinkData = {
  pulse?: Pulse
  points?: { x: number; y: number }[]
  kind: string
  lag: number
  strength: number
  stability: number
  nBoot: number
  origin: string
  dim?: boolean
  emphasis?: 'path' | 'act' | null
  showLabel?: boolean
  fresh?: boolean      // not in the previous revision of the graph
  tests?: { tested: number; agreed: number; opposed: number; from_fixes?: number; verdict?: 'confirmed' | 'contradicted' | null }
  timeStep?: string
}

/** Orthogonal polyline with softly rounded corners through ELK's route. */
function roundedPath(pts: { x: number; y: number }[], r = 7): [string, number, number] {
  if (pts.length < 2) return ['', 0, 0]
  let d = `M${pts[0].x},${pts[0].y}`
  for (let i = 1; i < pts.length - 1; i++) {
    const [a, b, c] = [pts[i - 1], pts[i], pts[i + 1]]
    const r1 = Math.min(r, Math.hypot(b.x - a.x, b.y - a.y) / 2, Math.hypot(c.x - b.x, c.y - b.y) / 2)
    const ux = Math.sign(b.x - a.x), uy = Math.sign(b.y - a.y), vx = Math.sign(c.x - b.x), vy = Math.sign(c.y - b.y)
    d += ` L${b.x - ux * r1},${b.y - uy * r1} Q${b.x},${b.y} ${b.x + vx * r1},${b.y + vy * r1}`
  }
  const last = pts[pts.length - 1]
  d += ` L${last.x},${last.y}`
  // label at the middle of the longest segment
  let best = 0, lx = pts[0].x, ly = pts[0].y
  for (let i = 1; i < pts.length; i++) {
    const len = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y)
    if (len > best) { best = len; lx = (pts[i].x + pts[i - 1].x) / 2; ly = (pts[i].y + pts[i - 1].y) / 2 }
  }
  return [d, lx, ly]
}

function width(strength: number) {
  const s = Math.abs(strength)
  return s >= 0.5 ? 3.25 : s >= 0.2 ? 2.25 : 1.5
}

/** The orange pulse: travels along this edge's path once, after `delay` ms. Correlations stop halfway and fade. */
function PulseOverlay({ path, pulse }: { path: string; pulse: Pulse }) {
  const trail = useRef<SVGPathElement>(null)
  const dot = useRef<SVGCircleElement>(null)
  useEffect(() => {
    const el = trail.current, c = dot.current
    if (!el || !c) return
    const len = el.getTotalLength()
    const stop = pulse.stopAt ?? 1
    el.style.strokeDasharray = `${len}`
    el.style.strokeDashoffset = `${len}`
    c.style.opacity = '0'
    let raf = 0
    // absolute clock: re-renders (the live stream re-renders often) continue the same animation
    const t0 = pulse.start + pulse.delay
    const tick = (now: number) => {
      const t = (now - t0) / pulse.duration
      if (t < 0) { raf = requestAnimationFrame(tick); return }
      if (pulse.reduced) {   // no travel: the whole edge lights up in sequence
        el.style.strokeDashoffset = '0'
        el.style.opacity = t < 1.6 ? '1' : '0.6'
        if (t < 1.6) raf = requestAnimationFrame(tick)
        return
      }
      const k = Math.min(t, 1) * stop
      const ease = 1 - Math.pow(1 - k / stop, 2)
      const at = ease * stop * len
      el.style.strokeDashoffset = `${len - at}`
      const pt = el.getPointAtLength(at)
      c.setAttribute('cx', `${pt.x}`)
      c.setAttribute('cy', `${pt.y}`)
      const fading = stop < 1 && t > 1
      const fade = fading ? Math.max(0, 1 - (t - 1) / 0.6) : 1
      c.style.opacity = `${fade}`
      el.style.opacity = `${stop < 1 ? fade : 1}`
      if (t < 1 || (fading && fade > 0)) raf = requestAnimationFrame(tick)
      else if (stop >= 1) c.style.opacity = '0'
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [path, pulse.start, pulse.delay, pulse.duration, pulse.stopAt, pulse.reduced])
  return (
    <g pointerEvents="none">
      <path ref={trail} d={path} fill="none" stroke="var(--color-act)" strokeWidth={4} strokeLinecap="round"
        style={{ filter: 'drop-shadow(0 0 3px rgb(242 97 12 / 0.55))' }} />
      <circle ref={dot} r={5.5} fill="var(--color-act)" stroke="var(--color-white)" strokeWidth={1.5} />
    </g>
  )
}

/** Causal links are drawn like pipes (orthogonal); correlations float (curved, dashed). */
export const LinkEdge = memo(function LinkEdge(p: EdgeProps) {
  const d = p.data as LinkData
  const causal = d.kind === 'causal' || d.kind === 'undirected'
  const [path, lx, ly] = causal && d.points?.length
    ? roundedPath(d.points)
    : causal
    ? getSmoothStepPath({ sourceX: p.sourceX, sourceY: p.sourceY, targetX: p.targetX, targetY: p.targetY,
        sourcePosition: p.sourcePosition, targetPosition: p.targetPosition, borderRadius: 8, offset: 14 })
    : getBezierPath({ sourceX: p.sourceX, sourceY: p.sourceY, targetX: p.targetX, targetY: p.targetY,
        sourcePosition: p.sourcePosition, targetPosition: p.targetPosition, curvature: 0.35 })
  const weak = d.kind === 'causal' && d.origin === 'discovered' && d.nBoot > 0 && d.stability < 0.6
  const color = d.emphasis === 'act' ? 'var(--color-act)'
    : d.kind === 'correlation_only' ? 'var(--color-corr)'
    : d.kind === 'hidden_confounder' ? 'var(--color-ink-2)'
    : d.kind === 'undirected' ? 'var(--color-ink-2)'
    : 'var(--color-cause)'
  const marker = d.kind === 'causal' ? (d.emphasis === 'act' ? 'url(#arrow-act)' : 'url(#arrow-cause)')
    : d.kind === 'correlation_only' ? 'url(#arrow-corr)' : undefined
  const how = d.origin === 'knowledge' ? 'your knowledge' : d.origin === 'definition' ? 'definition'
    : d.origin === 'recent' ? 'new lately'
    : d.nBoot ? `${Math.round(d.stability * d.nBoot)}/${d.nBoot}` : 'not re-tested'
  const t = d.tests
  const moved = t ? t.agreed + t.opposed : 0
  const tested = t && moved ? `, ${t.agreed} of ${moved} lever changes agree` : ''
  return (
    <>
      <BaseEdge id={p.id} path={path} markerEnd={marker}
        style={{
          stroke: color, strokeWidth: d.kind === 'correlation_only' || d.kind === 'undirected' ? 1.25 : d.kind === 'hidden_confounder' ? 1.5 : width(d.strength),
          strokeDasharray: d.kind === 'correlation_only' ? '4 3' : d.kind === 'hidden_confounder' ? '1 3' : undefined,
          opacity: d.dim ? 0.15 : weak ? 0.55 : 1, transition: 'opacity 160ms',
        }} />
      {d.fresh && !d.dim && <path d={path} fill="none" className="edge-fresh" pointerEvents="none" />}
      {d.pulse && <PulseOverlay path={path} pulse={d.pulse} />}
      {d.showLabel && (
        <EdgeLabelRenderer>
          <div className="nodrag nopan num pointer-events-none absolute border border-rule bg-sheet px-1 text-[11px] leading-4"
            style={{ transform: `translate(-50%, -50%) translate(${lx}px, ${ly}px)`,
              color: d.kind === 'correlation_only' || d.kind === 'hidden_confounder' ? 'var(--color-ink-2)' : 'var(--color-ink)' }}>
            {d.kind === 'correlation_only' ? `r ${d.strength.toFixed(2)}, not a cause`
              : d.kind === 'hidden_confounder' ? `r ${d.strength.toFixed(2)}, unexplained`
              : `${stepsAsTime(d.lag, d.timeStep)}, ${how}${tested}`}
          </div>
        </EdgeLabelRenderer>
      )}
      {!d.showLabel && !d.dim && t?.verdict && (
        <EdgeLabelRenderer>
          <div className={`nodrag nopan pointer-events-none absolute grid size-[15px] place-items-center rounded-full border bg-sheet text-[9px] leading-none ${t.verdict === 'confirmed' ? 'border-ok text-ok' : 'border-risk text-risk'}`}
            style={{ transform: `translate(-50%, -50%) translate(${lx}px, ${ly}px)` }}
            title={`${t.agreed} of ${moved} changes to the lever moved this the predicted way`} aria-hidden>
            {t.verdict === 'confirmed' ? '✓' : '✗'}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  )
})


/** Shared SVG definitions: arrowheads per meaning, the "inferred" hatch, rendered once. */
export function SvgDefs() {
  const arrow = (id: string, color: string) => (
    <marker id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse"
      orient="auto-start-reverse">
      <path d="M0,1 L9,5 L0,9 z" fill={color} />
    </marker>
  )
  return (
    <svg width={0} height={0} style={{ position: 'absolute' }} aria-hidden>
      <defs>
        {arrow('arrow-cause', 'var(--color-cause)')}
        {arrow('arrow-corr', 'var(--color-corr)')}
        {arrow('arrow-act', 'var(--color-act)')}
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" fill="var(--color-sheet)" />
          <line x1="0" y1="0" x2="0" y2="6" stroke="var(--color-ink-2)" strokeWidth="1.2" opacity="0.5" />
        </pattern>
      </defs>
    </svg>
  )
}
