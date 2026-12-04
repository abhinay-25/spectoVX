/**
 * One client, two modes (VITE_API_MODE): "fixtures" serves recorded JSON from /fixtures with realistic latency
 * and replays the recorded stream; "live" talks to the FastAPI server. Components never know which.
 */
import type { SystemSpec } from './spec'
import type {
  BaselineResult, CausalGraph, GraphRevision, Recommendation, ResultsBundle, ScenarioSummary, StreamEvent,
  SystemSummary, VerifyResult, WhatIfResult, ApiErrorBody, PlaygroundCreated, TruthScore, UploadResult, FaultOption,
} from './models'

export const MODE: 'fixtures' | 'live' = import.meta.env.VITE_API_MODE === 'live' ? 'live' : 'fixtures'
const BASE = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000') + '/api/v1'

export class ApiError extends Error {
  body: ApiErrorBody
  status: number
  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.status = status
    this.body = body
  }
}

// ---- fixtures ----------------------------------------------------------------------------------------------
const FIX = import.meta.glob('../../../fixtures/*.json', { eager: true, import: 'default' }) as Record<string, unknown>
import streamRaw from '../../../fixtures/stream_sample.ndjson?raw'

function fixture<T>(name: string): T {
  const hit = Object.entries(FIX).find(([k]) => k.endsWith('/' + name))
  if (!hit) throw new Error(`fixture ${name} missing`)
  const { _fixture, items, ...rest } = hit[1] as Record<string, unknown>
  void _fixture
  return (items ?? rest) as T
}
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
const latency = () => wait(150 + Math.random() * 450)

// ---- live --------------------------------------------------------------------------------------------------
/** The server closed this session (it keeps a few at once and closes the least recently used). */
function sessionLost() {
  window.dispatchEvent(new CustomEvent('causaltwin:session-lost'))
}

async function http<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const json = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = (json as { error?: ApiErrorBody }).error ?? { code: 'http_' + res.status, message: res.statusText }
    if (err.code === 'unknown_session') sessionLost()
    throw new ApiError(res.status, err as ApiErrorBody)
  }
  return json as T
}

// ---- API -----------------------------------------------------------------------------------------------------
export const api = {
  async systems(): Promise<SystemSummary[]> {
    if (MODE === 'fixtures') {
      await latency()
      return [{ id: 'cloud_checkout', name: 'Cloud checkout service', description: 'Checkout API of a food-delivery app during the dinner rush.', domain: 'cloud_checkout', n_variables: 11, has_simulator: true }]
    }
    return http('GET', '/systems')
  },
  async scenarios(systemId: string): Promise<ScenarioSummary[]> {
    if (MODE === 'fixtures') {
      await latency()
      return [{ id: 'payment_slowdown_dinner', name: 'Payment slowdown at dinner rush', description: 'The payment provider degrades at 20:00 on the busiest evening.', fault: 'payment_provider_slowdown' }]
    }
    return http('GET', `/systems/${systemId}/scenarios`)
  },
  async startSession(systemId: string, scenarioId: string): Promise<string> {
    if (MODE === 'fixtures') {
      await latency()
      return 'fixture-session'
    }
    return (await http<{ session_id: string }>('POST', `/systems/${systemId}/sessions`, { scenario_id: scenarioId })).session_id
  },
  async spec(systemId: string): Promise<SystemSpec> {
    if (MODE === 'fixtures') { await latency(); return fixture('spec.json') }
    return http('GET', `/systems/${systemId}`)
  },
  async graph(sid: string): Promise<CausalGraph> {
    if (MODE === 'fixtures') { await latency(); return fixture('graph.json') }
    return http('GET', `/sessions/${sid}/graph`)
  },
  async graphHistory(sid: string): Promise<GraphRevision[]> {
    if (MODE === 'fixtures') { await latency(); return fixture('graph_history.json') }
    return http('GET', `/sessions/${sid}/graph/history`)
  },
  async whatIf(sid: string, interventions: Record<string, number>): Promise<WhatIfResult> {
    if (MODE === 'fixtures') {
      await latency()
      // the recording holds two what-ifs: the engine's fix and the ML model's fix; other slider moves reuse the first
      const ml = fixture<BaselineResult>('baseline.json').naive_fix.changes
      const isMl = Object.keys(interventions).length > 0 && Object.entries(interventions).every(([k, v]) => ml[k]?.to === v)
      return { ...fixture<WhatIfResult>(isMl ? 'whatif_baseline.json' : 'whatif.json'), interventions }
    }
    return http('POST', `/sessions/${sid}/whatif`, { interventions, horizon_steps: 15 })
  },
  async recommend(sid: string, targetRisk = 0.2): Promise<Recommendation> {
    if (MODE === 'fixtures') { await wait(900); return fixture('recommendation.json') }
    return http('GET', `/sessions/${sid}/recommend?target_risk=${targetRisk}`)
  },
  async baseline(sid: string): Promise<BaselineResult> {
    if (MODE === 'fixtures') { await latency(); return fixture('baseline.json') }
    return http('GET', `/sessions/${sid}/baseline`)
  },
  async verify(sid: string, option: 'causal' | 'baseline', changes: Record<string, number>): Promise<VerifyResult> {
    if (MODE === 'fixtures') {
      await latency()
      return fixture(option === 'causal' ? 'verify_causal.json' : 'verify_baseline.json')
    }
    return http('POST', `/sessions/${sid}/verify`, { option, changes })
  },
  async reset(sid: string): Promise<void> {
    if (MODE === 'fixtures') { await latency(); return }
    await http('POST', `/sessions/${sid}/reset`)
  },
  /** Faults Break-it mode can inject into this session (live simulated sessions only). */
  async faults(sid: string): Promise<FaultOption[]> {
    if (MODE === 'fixtures') return []
    return http('GET', `/sessions/${sid}/faults`)
  },
  async breakIt(sid: string, id: string, kind: 'inject_fault' | 'rewire' = 'inject_fault'): Promise<string> {
    const params = kind === 'rewire' ? { rewire: id } : { fault: id, delay: 1 }
    return (await http<{ message: string }>('POST', `/sessions/${sid}/break`, { kind, params })).message
  },
  /** Register a system spec (JSON is valid YAML). Live mode only. */
  async createSystem(spec: object): Promise<string> {
    if (MODE === 'fixtures') throw new ApiError(409, { code: 'needs_live', message: 'Learning from your data needs the live server.' } as ApiErrorBody)
    return (await http<{ id: string }>('POST', '/systems', spec)).id
  },
  /** Upload history for a registered system; the server cleans it and starts learning. */
  async upload(systemId: string, csv: string, eventLog?: string): Promise<UploadResult> {
    if (MODE === 'fixtures') throw new ApiError(409, { code: 'needs_live', message: 'Learning from your data needs the live server.' } as ApiErrorBody)
    const form = new FormData()
    form.append('file', new Blob([csv], { type: 'text/csv' }), 'data.csv')
    if (eventLog) form.append('events', new Blob([eventLog], { type: 'text/csv' }), 'events.csv')
    const res = await fetch(`${BASE}/systems/${systemId}/data`, { method: 'POST', body: form })
    const json = await res.json().catch(() => ({}))
    if (!res.ok) throw new ApiError(res.status, ((json as { error?: ApiErrorBody }).error ?? { code: 'http_' + res.status, message: res.statusText }) as ApiErrorBody)
    return json as UploadResult
  },
  /** Invent a random system on the server and start a live session on it (live mode only). */
  async playground(seed?: number, nVars?: number): Promise<PlaygroundCreated> {
    if (MODE === 'fixtures') throw new ApiError(409, { code: 'needs_live', message: 'Inventing a system needs the live server.' } as ApiErrorBody)
    return http('POST', '/playground', { seed: seed ?? null, n_vars: nVars ?? null })
  },
  /** How the discovered graph compares with the hidden wiring (simulated systems only). */
  async truthScore(sid: string): Promise<TruthScore> {
    if (MODE === 'fixtures') throw new ApiError(409, { code: 'needs_live', message: 'Needs the live server.' } as ApiErrorBody)
    return http('GET', `/sessions/${sid}/truth-score`)
  },
  async results(): Promise<ResultsBundle> {
    if (MODE === 'fixtures') { await latency(); return fixture('results.json') }
    return http('GET', '/results')
  },
}

/** Subscribe to the session stream. Returns an unsubscribe function. Reconnects with backoff in live mode. */
export function subscribe(sid: string, onEvent: (e: StreamEvent) => void, onStatus?: (s: 'open' | 'retrying') => void): () => void {
  if (MODE === 'fixtures') {
    const lines = streamRaw.split('\n').slice(1).filter(Boolean).map((l) => JSON.parse(l) as StreamEvent)
    let i = 0
    let stopped = false
    onStatus?.('open')
    // replay the first 100 ticks at once as history, then 4 per second
    for (; i < 200 && i < lines.length; i++) onEvent(lines[i])
    const timer = setInterval(() => {
      if (stopped) return
      for (let k = 0; k < 2 && i < lines.length; k++, i++) onEvent(lines[i])
      if (i >= lines.length) clearInterval(timer)
    }, 250)
    return () => { stopped = true; clearInterval(timer) }
  }
  let es: EventSource | null = null
  let delay = 500
  let closed = false
  const open = () => {
    es = new EventSource(`${BASE}/sessions/${sid}/stream`)
    for (const name of ['tick', 'risk', 'graph', 'job'] as const) {
      es.addEventListener(name, (msg) => onEvent({ event: name, data: JSON.parse((msg as MessageEvent).data) } as StreamEvent))
    }
    es.onopen = () => { delay = 500; onStatus?.('open') }
    es.onerror = () => {
      es?.close()
      if (closed) return
      onStatus?.('retrying')
      // a stream cannot report its status code: ask once whether the session still exists before retrying
      fetch(`${BASE}/sessions/${sid}/faults`).then(async (r) => {
        const code = r.status === 404 ? ((await r.json().catch(() => ({}))) as { error?: { code?: string } }).error?.code : null
        if (code === 'unknown_session') { closed = true; sessionLost() }
        else if (!closed) setTimeout(open, delay)
      }).catch(() => { if (!closed) setTimeout(open, delay) })
      delay = Math.min(delay * 2, 8000)
    }
  }
  open()
  return () => { closed = true; es?.close() }
}
