/** The system spec as served by GET /systems/{id} (mirrors backend engine/spec.py). */
export interface SpecVariable {
  id: string
  label: string
  unit: string
  role: 'exogenous' | 'controllable' | 'measured'
  dtype: 'float' | 'int'
  bounds: [number, number] | null
  cost_per_unit: number | null
  max_step_change: number | null
}
export interface SystemSpec {
  id: string
  name: string
  description: string
  time_step: string
  variables: SpecVariable[]
  events: { id: string; label: string; effect_window: number }[]
  failure: { label: string; any_of: { var: string; op: string; value: number }[]; horizon_steps: number }
}
