import { api, MODE } from '../api/client'
import { useApp } from './store'

/** Apply the engine's fix or the ML model's fix: play the pulse, verify, and (recorded mode) show the outcome. */
export async function applyFix(which: 'causal' | 'baseline') {
  const s = useApp.getState()
  const opt = which === 'causal' ? s.rec?.options[0] : s.baseline?.naive_fix
  if (!opt || !s.sessionId || s.playing) return null
  const changes = Object.fromEntries(Object.entries(opt.changes).map(([k, c]) => [k, c.to]))
  s.setPlaying(which)
  const v = await api.verify(s.sessionId, which, changes)
  // the outcome lands when the pulse reaches failure, not while the cause is still travelling
  await new Promise<void>((done) => {
    if (!useApp.getState().playing) return done()
    const stop = useApp.subscribe((st) => { if (!st.playing) { stop(); done() } })
  })
  useApp.getState().setVerify(which, v)
  if (MODE === 'fixtures' && v.prevented) {
    // a recording cannot react to a change: show the verified outcome instead of the recorded failure
    const risk = useApp.getState().risk
    useApp.getState().holdRisk(opt.risk_after)
    useApp.setState({ risk: { t: risk?.t ?? 0, risk: opt.risk_after, horizon_steps: risk?.horizon_steps ?? 15 } })
  }
  return v
}
