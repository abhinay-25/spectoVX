import * as Select from '@radix-ui/react-select'
import { useQuery } from '@tanstack/react-query'
import { api, MODE } from '../api/client'
import { useQueryClient } from '@tanstack/react-query'
import { useApp } from '../state/store'

function Picker({ label, value, items, onChange }: {
  label: string; value: string; items: { id: string; name: string }[]; onChange: (v: string) => void
}) {
  return (
    <Select.Root value={value} onValueChange={onChange}>
      <Select.Trigger aria-label={label}
        className="flex items-center gap-2 border border-rule bg-sheet px-3 py-1 text-sm rounded-[var(--radius-ctl)] hover:border-ink-2">
        <span className="text-ink-2">{label}</span>
        <Select.Value />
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

export function TopBar() {
  const { systemId, scenarioId, live, setLive, streamStatus, view, setView, setStory, sessionId, resetLive } = useApp()
  const pickSystem = async (id: string) => {
    const sc = await api.scenarios(id)
    resetLive()
    useApp.setState({ systemId: id, scenarioId: sc[0]?.id ?? '', graph: null })
  }
  const pickScenario = (id: string) => { resetLive(); useApp.setState({ scenarioId: id, graph: null }) }
  const qc = useQueryClient()
  const reset = async () => {
    if (sessionId) await api.reset(sessionId)
    resetLive()
    qc.invalidateQueries()
  }
  const systems = useQuery({ queryKey: ['systems'], queryFn: api.systems })
  const scenarios = useQuery({ queryKey: ['scenarios', systemId], queryFn: () => api.scenarios(systemId) })
  return (
    <header className="flex items-center gap-4 border-b border-rule px-5 py-2.5">
      <h1 className="text-lg font-semibold tracking-tight">CausalTwin</h1>
      <Picker label="System" value={systemId} items={systems.data ?? []} onChange={pickSystem} />
      <Picker label="Scenario" value={scenarioId} items={scenarios.data ?? []} onChange={pickScenario} />
      <nav aria-label="Views" className="ml-2 flex text-sm">
        {(['room', 'results'] as const).map((v) => (
          <button key={v} type="button" aria-current={view === v ? 'page' : undefined} onClick={() => setView(v)}
            className={`border-b-2 px-3 py-1 ${view === v ? 'border-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
            {v === 'room' ? 'Control room' : 'Results'}
          </button>
        ))}
      </nav>
      <div className="ml-auto flex items-center gap-3 text-sm">
        {view === 'room' && <button type="button" onClick={() => setStory(0)} className="underline underline-offset-2">Walk me through it</button>}
        {view === 'room' && <button type="button" onClick={reset} className="text-ink-2 underline underline-offset-2">Reset scenario</button>}
        {MODE === 'fixtures' && <span className="text-ink-2">Recorded session</span>}
        <span className="flex items-center gap-1.5 text-ink-2" aria-live="polite">
          <span className={`inline-block size-2 rounded-full ${streamStatus === 'open' && live ? 'bg-ok' : 'bg-corr'}`} />
          {streamStatus === 'retrying' ? 'Reconnecting' : live ? 'Live' : 'Paused'}
        </span>
        <button type="button" onClick={() => setLive(!live)}
          className="border border-rule bg-sheet px-3 py-1 rounded-[var(--radius-ctl)] hover:border-ink-2">
          {live ? 'Pause' : 'Resume'}
        </button>
      </div>
    </header>
  )
}
