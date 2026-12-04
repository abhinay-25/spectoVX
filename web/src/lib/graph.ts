import type { CausalGraph } from '../api/models'

/** True when a chain of discovered causes runs from `from` to the failure node. */
export function reachesFailure(graph: CausalGraph | null, from: string | undefined): boolean {
  if (!graph || !from) return false
  const next = new Map<string, string[]>()
  for (const e of graph.edges) if (e.kind === 'causal') next.set(e.source, [...(next.get(e.source) ?? []), e.target])
  const seen = new Set([from]), todo = [from]
  while (todo.length) {
    for (const n of next.get(todo.pop()!) ?? []) {
      if (n === 'failure') return true
      if (!seen.has(n)) { seen.add(n); todo.push(n) }
    }
  }
  return false
}
