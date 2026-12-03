# Generalisation: 10 random systems (seeds 1000..)

Systems invented at random (size, wiring, delays, nonlinear effects, levers, costs, failure rule). No tiers, no knowledge links: everything discovered from data.

Discovery vs exact truth: precision 0.94, recall 0.83, ancestral precision 0.95

| Incidents a single lever can fix (n = 1) | Causal engine | ML baseline |
|---|---|---|
| Picked an effective lever | 100% | 0% |
| Avoided at least half the failing minutes | 100% | 0% |
| Mean share of failing minutes avoided | 79% | 21% |

Incidents no single lever can fix (n = 9): the engine abstained on 4; mean failing minutes avoided: causal 9%, ML 6%.

Engine errors (crashes): 0.

Mean time per system (generate, discover, fit, recommend, verify): 12.0 s. Command: `uv run python -m causaltwin.evaluate.generalization --n 30 --seed 1000`
