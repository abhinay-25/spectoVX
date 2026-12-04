# Demo script (3:45, form limit 5:00)

Every number below comes from the recorded session (`fixtures/`) or `docs/results/`; re-check them after any
re-recording. Run the live app for the parts marked *live*, the recorded page for the rest.

| Time | Show | Say |
|---|---|---|
| 0:00 | Control room, banner "Checkout failing since 20:00", gauge at 100% | It is the dinner rush and checkout is failing. The usual question is "what will fail". Ours is "why, and what is the smallest change that stops it". |
| 0:20 | Find the fix, then the "What the ML model blames" panel | A normal ML model predicts this failure well (AUC 0.86), and it blames web replicas. Its fix: cut them from 23 to 13. |
| 0:40 | Hover the causal path; read the confidence line and the "Checked" line | CausalTwin learned a cause-and-effect graph from seven days of monitoring. Web replicas only move with load. The cause runs through payment replicas: 5 to 7, risk from 100% to 0%, and it says how sure it is and what it checked before showing the fix. |
| 1:10 | Apply fix: the orange pulse runs along the path; risk falls when it arrives | The change travels along the real causes with their real delays. In the simulator: 41 failing minutes in the next hour without action, 2 with this fix. |
| 1:30 | Try the ML model's fix | The ML fix moves a real lever the wrong way. Our causal model forecast it would leave the risk at 100%; the simulator agrees: 41 failing minutes become 58. |
| 1:50 | Results page: both scoreboard tables, then "Systems nobody designed" | Not one lucky demo: random incidents on two domains, judged by ground truth, including where ML wins (bold marks the better side). On 40 systems nobody designed, two attempts with learning prevent 47% of fixable incidents against 24% for ML. |
| 2:25 | *live* Invent a system, then the answer key | Here the server invents a system with random wiring and delays. The engine has never seen it; the answer key shows how many of the hidden links it found. |
| 2:50 | Your data: use the example machine history, Learn | Any system works: drop in a CSV, say which columns you can change and when it counts as failing. On this machine it picks coolant flow, and it tells you to test the change safely because there is no simulator behind your data. |
| 3:15 | *live* Break something; Download incident report | Break it live and watch it respond; every session ends as a postmortem with the audit trail. |
| 3:30 | README "How it scales" and honest limits | It runs on a laptop CPU with zero LLM tokens; a new domain is a YAML file. We publish where it loses, and why. |

Recording tips: 1440 × 900 window, browser zoom 100%, hide bookmarks, cursor visible. Record the live parts with the
API already warm (open the page once beforehand so the graph is cached).
