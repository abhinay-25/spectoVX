import * as Select from '@radix-ui/react-select'
import { useQuery } from '@tanstack/react-query'
import { api, MODE } from '../api/client'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useApp } from '../state/store'

function Picker({ label, value, items, onChange }: {
  label: string; value: string; items: { id: string; name: string }[]; onChange: (v: string) => void
}) {
  return (
    <Select.Root value={value} onValueChange={onChange}>
      <Select.Trigger aria-label={label}
        className="flex max-w-[260px] items-center gap-2 whitespace-nowrap border border-rule bg-sheet px-3 py-1 text-sm rounded-[var(--radius-ctl)] hover:border-ink-2">
        <span className="text-ink-2">{label}</span>
        <span className="truncate"><Select.Value /></span>
        <Select.Icon className="text-ink-2" aria-hidden>▾</Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content position="popper" sideOffset={4} className="border border-rule bg-sheet text-sm shadow-none">
          <Select.Viewport className="p-1">
            {items.map((it) => (
              <Select.Item key={it.id} value={it.id}
                className="cursor-pointer px-3 py-1 outline-none data-[highlighted]:bg-film">
                <Select.ItemText>{it.name}</Select.ItemText>
              </Select.Item>
            ))}
          </Select.Viewport>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  )
}

/** Break-it mode: inject a fault into the live simulator and watch the engine notice and respond. */
function BreakIt() {
  const { sessionId, setRec, setBaseline, setVerify } = useApp()
  const [note, setNote] = useState<string | null>(null)
  const faults = useQuery({ queryKey: ['faults', sessionId], queryFn: () => api.faults(sessionId!), enabled: !!sessionId })
  if (!faults.data?.length) return null
  const pick = async (id: string) => {
    const kind = faults.data?.find((f) => f.id === id)?.kind ?? 'inject_fault'
    try {
      setNote(await api.breakIt(sessionId!, id, kind))
      setRec(null); setBaseline(null); setVerify('causal', null); setVerify('baseline', null)   // the old advice is stale now
    } catch (e) {
      setNote(`Could not break it: ${(e as Error).message}`)
    }
    setTimeout(() => setNote(null), kind === 'rewire' ? 14000 : 8000)
  }
  return (
    <>
      <Select.Root value="" onValueChange={pick}>
        <Select.Trigger aria-label="Break something"
          className="flex items-center gap-2 border border-risk/50 bg-sheet px-3 py-1 text-sm text-risk rounded-[var(--radius-ctl)] hover:border-risk">
          <Select.Value placeholder="Break something" />
          <Select.Icon aria-hidden>▾</Select.Icon>
        </Select.Trigger>
        <Select.Portal>
          <Select.Content position="popper" sideOffset={4} className="border border-rule bg-sheet text-sm">
            <Select.Viewport className="p-1">
              {([['inject_fault', 'Something goes wrong for a while'], ['rewire', 'The system starts working differently']] as const)
                .map(([kind, title]) => {
                  const items = faults.data.filter((f) => (f.kind ?? 'inject_fault') === kind)
                  return items.length > 0 && (
                    <Select.Group key={kind}>
                      <Select.Label className="px-3 pt-1.5 pb-0.5 text-xs text-ink-2">{title}</Select.Label>
                      {items.map((f) => (
                        <Select.Item key={f.id} value={f.id} className="cursor-pointer px-3 py-1 outline-none data-[highlighted]:bg-film">
                          <Select.ItemText>{f.label}</Select.ItemText>
                        </Select.Item>
                      ))}
                    </Select.Group>
                  )
                })}
            </Select.Viewport>
          </Select.Content>
        </Select.Portal>
      </Select.Root>
      {note && <span className="text-sm text-risk" role="status">{note}</span>}
    </>
  )
}

export function TopBar() {
  const { systemId, scenarioId, live, setLive, streamStatus, view, setView, setStory, sessionId, resetLive, playground,
    enterPlayground, leavePlayground, uploaded } = useApp()
  const [inventing, setInventing] = useState<string | null>(null)
  const pickSystem = async (id: string) => {
    const sc = await api.scenarios(id)
    if (playground || uploaded) { leavePlayground(id, sc[0]?.id ?? ''); return }
    resetLive()
    useApp.setState({ systemId: id, scenarioId: sc[0]?.id ?? '', graph: null })
  }
  const invent = async () => {
    setInventing('Inventing a system and running its history')
    try {
      const p = await api.playground()
      enterPlayground(p.system_id, p.session_id, p.seed, p.n_variables)
      qc.invalidateQueries({ queryKey: ['systems'] })
      setInventing(null)
    } catch (e) {
      setInventing(`Could not invent a system: ${(e as Error).message}`)
    }
  }
  const pickScenario = (id: string) => { resetLive(); useApp.setState({ scenarioId: id, graph: null }) }
  const qc = useQueryClient()
  const reset = async () => {
    if (sessionId) await api.reset(sessionId)
    resetLive()
    qc.invalidateQueries()
  }
  const systems = useQuery({ queryKey: ['systems'], queryFn: api.systems })
  // invented systems stay out of the picker unless one is running now
  const systemItems = (systems.data ?? []).filter((s) => (s.has_simulator && !s.id.startsWith('random_')) || s.id === systemId)
  const scenarios = useQuery({ queryKey: ['scenarios', systemId], queryFn: () => api.scenarios(systemId), enabled: !playground && !uploaded })
  return (
    <header className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2 whitespace-nowrap border-b border-rule px-5 py-2.5">
      <h1 className="text-lg font-semibold tracking-tight">CausalTwin</h1>
      <Picker label="System" value={systemId} items={systemItems} onChange={pickSystem} />
      {uploaded
        ? <span className="text-sm text-ink-2">Your data, <span className="num text-ink">{uploaded.rows}</span> rows</span>
        : playground
        ? <span className="text-sm text-ink-2">Invented incident, seed <span className="num text-ink">{playground.seed}</span></span>
        : <Picker label="Scenario" value={scenarioId} items={scenarios.data ?? []} onChange={pickScenario} />}
      {MODE === 'live' && view === 'room' && (
        <button type="button" onClick={invent} disabled={inventing !== null && !inventing.startsWith('Could')}
          className="border border-rule bg-sheet px-3 py-1 text-sm rounded-[var(--radius-ctl)] hover:border-ink-2 disabled:text-ink-2">
          {playground ? 'Invent another system' : 'Invent a system'}
        </button>
      )}
      {inventing && <span className="text-sm text-ink-2" role="status">{inventing}</span>}
      <nav aria-label="Views" className="ml-2 flex text-sm">
        {(['room', 'data', 'results'] as const).map((v) => (
          <button key={v} type="button" aria-current={view === v ? 'page' : undefined} onClick={() => setView(v)}
            className={`border-b-2 px-3 py-1 ${view === v ? 'border-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
            {v === 'room' ? 'Control room' : v === 'data' ? 'Your data' : 'Results'}
          </button>
        ))}
      </nav>
      <div className="ml-auto flex flex-wrap items-center gap-3 text-sm">
        {view === 'room' && !uploaded && !playground && <button type="button" onClick={() => setStory(0)} className="underline underline-offset-2">Walk me through it</button>}
        {view === 'room' && !uploaded && MODE === 'live' && <BreakIt />}
        {view === 'room' && !uploaded && <button type="button" onClick={reset} className="text-ink-2 underline underline-offset-2">Reset scenario</button>}
        {MODE === 'fixtures' && <span className="text-ink-2">Recorded session</span>}
        {!uploaded && (
          <>
            <span className="flex items-center gap-1.5 text-ink-2" aria-live="polite">
              <span className={`inline-block size-2 rounded-full ${streamStatus === 'open' && live ? 'bg-ok' : 'bg-corr'}`} />
              {streamStatus === 'retrying' ? 'Reconnecting' : !live ? 'Paused' : MODE === 'fixtures' ? 'Replaying' : 'Live'}
            </span>
            <button type="button" onClick={() => setLive(!live)}
              className="border border-rule bg-sheet px-3 py-1 rounded-[var(--radius-ctl)] hover:border-ink-2">
              {live ? 'Pause' : 'Resume'}
            </button>
          </>
        )}
      </div>
    </header>
  )
}
