# Generalisation: 20 hard systems (seeds 5000..)

Systems from the second, independent generator (sim/domains/hard_system.py): each has a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a regime change, extreme scales, missing data, and 30 s or hourly steps. No tiers, no knowledge links: everything discovered from data.

Discovery vs exact truth: precision 0.90, recall 0.75, ancestral precision 0.91

| Incidents a single lever can fix (n = 10) | Causal engine | ML baseline |
|---|---|---|
| Picked an effective lever | 90% | 90% |
| Avoided at least half the failing minutes | 80% | 60% |
| Mean share of failing minutes avoided | 70% | 54% |

Closed loop (act, observe 4 minutes, learn, act again; scoreboard rules):

| Incidents | Causal: prevented | ML: prevented | Granger: prevented | Causal: mean minutes avoided | ML: mean minutes avoided | Granger: mean minutes avoided |
|---|---|---|---|---|---|---|
| Fixable by one lever (n = 10) | 50% | 20% | 50% | 81% | 41% | 73% |
| All (n = 20) | 25% | 10% | 25% | 42% | 22% | 39% |

Incidents no single lever can fix (n = 10): the engine abstained on 7; mean failing minutes avoided: causal 1%, ML 4%.

Unexplained links flagged: 0 in 0 systems; 0 of them are related in the true wiring.

Engine errors (crashes): 0.

Mean time per system (generate, discover, fit, recommend, verify): 25.1 s. Command: `uv run python -m causaltwin.evaluate.generalization --n 20 --seed 5000 --generator hard`
