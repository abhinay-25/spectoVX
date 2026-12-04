# Generalisation: 19 hard systems (seeds 6000..)

Systems from the second, independent generator (sim/domains/hard_system.py): each has a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a regime change, extreme scales, missing data, and 30 s or hourly steps. No tiers, no knowledge links: everything discovered from data.

Discovery vs exact truth: precision 0.90, recall 0.85, ancestral precision 0.94

| Incidents a single lever can fix (n = 7) | Causal engine | ML baseline |
|---|---|---|
| Picked an effective lever | 100% | 43% |
| Avoided at least half the failing minutes | 100% | 43% |
| Mean share of failing minutes avoided | 87% | 44% |

Closed loop (act, observe 4 minutes, learn, act again; scoreboard rules):

| Incidents | Causal: prevented | ML: prevented | Granger: prevented | Causal: mean minutes avoided | ML: mean minutes avoided | Granger: mean minutes avoided |
|---|---|---|---|---|---|---|
| Fixable by one lever (n = 7) | 86% | 43% | 71% | 86% | 46% | 79% |
| All (n = 19) | 32% | 16% | 26% | 34% | 18% | 30% |

Incidents no single lever can fix (n = 12): the engine abstained on 10; mean failing minutes avoided: causal 1%, ML 0%.

Unexplained links flagged: 3 in 3 systems; 3 of them are related in the true wiring.

Engine errors (crashes): 0.

Mean time per system (generate, discover, fit, recommend, verify): 26.4 s. Command: `uv run python -m causaltwin.evaluate.generalization --n 20 --seed 6000 --generator hard`
