import { create } from 'zustand'
import type { BaselineResult, CausalGraph, DownstreamEffect, Recommendation, RiskEvent, TickEvent, VerifyResult } from '../api/models'

const MAX_TICKS = 360
/** Scenario id used while the session runs on an invented system (the server created the session already). */
export const PLAYGROUND_SCENARIO = 'invented-incident'
/** Scenario id while the session runs on data the person uploaded (no simulator behind it). */
export const UPLOAD_SCENARIO = 'your-data'

interface AppState {
  systemId: string
  scenarioId: string
  sessionId: string | null
  live: boolean
  streamStatus: 'idle' | 'open' | 'retrying'
  graph: CausalGraph | null
  ticks: TickEvent[]
  risk: RiskEvent | null
  selectedNode: string | null
  selectedEdge: string | null
  pending: Record<string, number>          // what-if slider values not yet applied
  effects: { source: 'whatif' | 'fix'; items: DownstreamEffect[] } | null   // forecast change per node, shown on the graph
  rec: Recommendation | null
  baseline: BaselineResult | null
  verify: { causal?: VerifyResult; baseline?: VerifyResult }
  playing: 'causal' | 'baseline' | null    // the signature animation in progress
  playStart: number                        // performance.now() when it started
  view: 'room' | 'results' | 'data'
  story: number | null                     // story-mode step, null when off
  heldRisk: number | null                  // recorded mode only: risk after a verified fix (the recording cannot react)
  job: { status: string; message: string; progress: number } | null   // what the engine is doing right now
  playground: { seed: number; nVariables: number } | null   // set when the session runs on an invented system
  uploaded: { name: string; rows: number; warnings: string[] } | null   // set when the session runs on uploaded data
  sessionEpoch: number                     // bumped to start a fresh demo session (the old one was closed)
  lostNote: string | null                  // why the view was reset, shown once
  setView: (v: AppState['view']) => void
  setStory: (s: number | null) => void
  holdRisk: (r: number | null) => void
  setRec: (r: Recommendation | null) => void
  setBaseline: (b: BaselineResult | null) => void
  setVerify: (k: 'causal' | 'baseline', v: VerifyResult | null) => void
  setPlaying: (p: AppState['playing']) => void
  setSession: (id: string) => void
  setLive: (v: boolean) => void
  setStreamStatus: (s: AppState['streamStatus']) => void
  setGraph: (g: CausalGraph) => void
  addTick: (t: TickEvent) => void
  setRisk: (r: RiskEvent) => void
  select: (node: string | null, edge?: string | null) => void
  setPending: (v: string, x: number | null) => void
  setEffects: (e: AppState['effects']) => void
  resetLive: () => void
  enterPlayground: (systemId: string, sessionId: string, seed: number, nVariables: number) => void
  leavePlayground: (systemId: string, scenarioId: string) => void
  enterUpload: (systemId: string, sessionId: string, info: { name: string; rows: number; warnings: string[] }) => void
}

export const useApp = create<AppState>((set) => ({
  systemId: 'cloud_checkout',
  scenarioId: 'payment_slowdown_dinner',
  sessionId: null,
  live: true,
  streamStatus: 'idle',
  graph: null,
  ticks: [],
  risk: null,
  selectedNode: null,
  selectedEdge: null,
  pending: {},
  effects: null,
  rec: null,
  baseline: null,
  verify: {},
  playing: null,
  playStart: 0,
  view: 'room',
  story: null,
  heldRisk: null,
  job: null,
  playground: null,
  uploaded: null,
  sessionEpoch: 0,
  lostNote: null,
  setView: (v) => set({ view: v }),
  setStory: (st) => set({ story: st }),
  holdRisk: (r) => set({ heldRisk: r }),
  setRec: (r) => set({ rec: r }),
  setBaseline: (b) => set({ baseline: b }),
  setVerify: (k, v) => set((s) => {
    const next = { ...s.verify }
    if (v) next[k] = v
    else delete next[k]
    return { verify: next }
  }),
  setPlaying: (p) => set({ playing: p, playStart: p ? performance.now() : 0 }),
  setSession: (id) => set({ sessionId: id, ticks: [], risk: null }),
  setLive: (v) => set({ live: v }),
  setStreamStatus: (s) => set({ streamStatus: s }),
  setGraph: (g) => set({ graph: g }),
  addTick: (t) => set((s) => (s.live ? { ticks: [...s.ticks.slice(-MAX_TICKS + 1), t] } : s)),
  setRisk: (r) => set((s) => (s.heldRisk !== null ? s : { risk: r })),
  select: (node, edge = null) => set({ selectedNode: node, selectedEdge: edge }),
  setEffects: (e) => set({ effects: e }),
  setPending: (v, x) => set((s) => {
    const next = { ...s.pending }
    if (x === null) delete next[v]
    else next[v] = x
    return { pending: next }
  }),
  resetLive: () => set({ ticks: [], risk: null, pending: {}, effects: null, rec: null, baseline: null, verify: {}, playing: null, heldRisk: null }),
  enterPlayground: (systemId, sessionId, seed, nVariables) => set({
    systemId, scenarioId: PLAYGROUND_SCENARIO, sessionId, graph: null, job: null, playground: { seed, nVariables }, uploaded: null,
    ticks: [], risk: null, pending: {}, effects: null, rec: null, baseline: null, verify: {}, playing: null, heldRisk: null,
    selectedNode: null, selectedEdge: null, view: 'room',
  }),
  enterUpload: (systemId, sessionId, info) => set({
    systemId, scenarioId: UPLOAD_SCENARIO, sessionId, graph: null, job: null, playground: null, uploaded: info,
    ticks: [], risk: null, pending: {}, effects: null, rec: null, baseline: null, verify: {}, playing: null, heldRisk: null,
    selectedNode: null, selectedEdge: null, view: 'room',
  }),
  leavePlayground: (systemId, scenarioId) => set({
    systemId, scenarioId, playground: null, uploaded: null, graph: null, job: null,
    ticks: [], risk: null, pending: {}, effects: null, rec: null, baseline: null, verify: {}, playing: null, heldRisk: null,
  }),
}))
