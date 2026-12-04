import ELK from 'elkjs/lib/elk.bundled.js'
import type { CausalGraph } from '../../api/models'

const elk = new ELK()
export const NODE_W = 66   // the bubble; its label hangs below and may be wider
export const NODE_H = 66
export type Pt = { x: number; y: number }

/** Left-to-right schematic: sources (demand, events) on the left, failure on the right. */
export async function layoutGraph(g: CausalGraph, prev?: Map<string, { x: number; y: number }>) {
  // only real causes shape the layout; correlations and unexplained links float on top (curved, like correlations)
  const structural = g.edges.filter((e) => e.kind === 'causal')
  const connected = new Set(structural.flatMap((e) => [e.source, e.target]))
  const nodes = g.nodes.filter((n) => connected.has(n.id))
  const hasIncoming = new Set(structural.filter((e) => e.source !== e.target).map((e) => e.target))
  const hasOutgoing = new Set(structural.filter((e) => e.source !== e.target).map((e) => e.source))
  const res = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.layered.spacing.nodeNodeBetweenLayers': '92',
      'elk.layered.spacing.edgeNodeBetweenLayers': '22',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '10',
      'elk.spacing.nodeNode': '58',
      'elk.spacing.edgeNode': '22',
      'elk.spacing.edgeEdge': '9',
      'elk.layered.mergeEdges': 'false',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.cycleBreaking.strategy': 'DEPTH_FIRST',
    },
    children: nodes.map((n) => ({
      id: n.id,
      width: n.role === 'event' ? 30 : NODE_W,
      height: n.role === 'event' ? 30 : NODE_H,
      layoutOptions: {
        // pin only true sources/sinks; ELK rejects a FIRST node that has incoming links
        'elk.layered.layering.layerConstraint':
          (n.role === 'exogenous' || n.role === 'event') && !hasIncoming.has(n.id) ? 'FIRST'
          : n.role === 'failure' && !hasOutgoing.has(n.id) ? 'LAST' : 'NONE',
      },
    })),
    edges: structural
      .filter((e) => e.source !== e.target && connected.has(e.source) && connected.has(e.target))
      .map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  })
  const pos = new Map<string, Pt>()
  for (const c of res.children ?? []) pos.set(c.id, { x: c.x ?? 0, y: c.y ?? 0 })
  const routes = new Map<string, Pt[]>()
  for (const e of res.edges ?? []) {
    const sec = (e as { sections?: { startPoint: Pt; endPoint: Pt; bendPoints?: Pt[] }[] }).sections?.[0]
    if (sec) routes.set(e.id, [sec.startPoint, ...(sec.bendPoints ?? []), sec.endPoint])
  }
  void prev
  return { pos, routes, visible: new Set(nodes.map((n) => n.id)) }
}

/** Every node from which `target` can be reached through causal edges (for path highlighting). */
export function ancestorsOf(g: CausalGraph, target: string): Set<string> {
  const parents = new Map<string, string[]>()
  for (const e of g.edges) if (e.kind === 'causal') parents.set(e.target, [...(parents.get(e.target) ?? []), e.source])
  const out = new Set<string>()
  const stack = [target]
  while (stack.length) {
    const n = stack.pop()!
    for (const p of parents.get(n) ?? []) if (!out.has(p)) { out.add(p); stack.push(p) }
  }
  return out
}

/** Causal edges on some path from `source` to the failure node. */
export function pathEdges(g: CausalGraph, source: string): Set<string> {
  const toFailure = ancestorsOf(g, 'failure')
  toFailure.add('failure')
  const out = new Set<string>()
  const seen = new Set<string>([source])
  const stack = [source]
  while (stack.length) {
    const n = stack.pop()!
    for (const e of g.edges) {
      if (e.kind !== 'causal' || e.source !== n || !toFailure.has(e.target)) continue
      out.add(e.id)
      if (!seen.has(e.target)) { seen.add(e.target); stack.push(e.target) }
    }
  }
  return out
}
