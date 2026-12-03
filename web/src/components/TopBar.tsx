import * as Select from '@radix-ui/react-select'
import { useQuery } from '@tanstack/react-query'
import { api, MODE } from '../api/client'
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
  const { systemId, scenarioId, live, setLive, streamStatus } = useApp()
  const systems = useQuery({ queryKey: ['systems'], queryFn: api.systems })
  const scenarios = useQuery({ queryKey: ['scenarios', systemId], queryFn: () => api.scenarios(systemId) })
  return (
    <header className="flex items-center gap-4 border-b border-rule px-5 py-2.5">
      <h1 className="text-lg font-semibold tracking-tight">CausalTwin</h1>
      <Picker label="System" value={systemId} items={systems.data ?? []} onChange={() => {}} />
      <Picker label="Scenario" value={scenarioId} items={scenarios.data ?? []} onChange={() => {}} />
      <div className="ml-auto flex items-center gap-3 text-sm">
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
