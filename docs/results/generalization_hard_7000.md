# Generalisation: 20 hard systems (seeds 7000..)

Systems from the second, independent generator (sim/domains/hard_system.py): each has a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a regime change, extreme scales, missing data, and 30 s or hourly steps. No tiers, no knowledge links: everything discovered from data.

Discovery vs exact truth: precision 0.93, recall 0.81, ancestral precision 0.94

| Incidents a single lever can fix (n = 8) | Causal engine | ML baseline |
|---|---|---|
| Picked an effective lever | 75% | 75% |
| Avoided at least half the failing minutes | 75% | 62% |
| Mean share of failing minutes avoided | 68% | 62% |

Closed loop (act, observe 4 minutes, learn, act again; scoreboard rules):

| Incidents | Causal: prevented | ML: prevented | Granger: prevented | Causal: mean minutes avoided | ML: mean minutes avoided | Granger: mean minutes avoided |
|---|---|---|---|---|---|---|
| Fixable by one lever (n = 8) | 50% | 38% | 62% | 70% | 58% | 74% |
| All (n = 20) | 20% | 15% | 25% | 34% | 30% | 44% |

Incidents no single lever can fix (n = 12): the engine abstained on 5; mean failing minutes avoided: causal 9%, ML 15%.

Unexplained links flagged: 2 in 2 systems; 2 of them are related in the true wiring.

Engine errors (crashes): 0.

Mean time per system (generate, discover, fit, recommend, verify): 29.7 s. Command: `uv run python -m causaltwin.evaluate.generalization --n 20 --seed 7000 --generator hard`
