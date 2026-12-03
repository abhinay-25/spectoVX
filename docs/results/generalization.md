# Generalisation: 40 random systems (seeds 2000..)

Systems invented at random (size, wiring, delays, nonlinear effects, levers, costs, failure rule). No tiers, no knowledge links: everything discovered from data.

Discovery vs exact truth: precision 0.92, recall 0.79, ancestral precision 0.94

| Incidents a single lever can fix (n = 17) | Causal engine | ML baseline |
|---|---|---|
| Picked an effective lever | 82% | 82% |
| Avoided at least half the failing minutes | 71% | 47% |
| Mean share of failing minutes avoided | 64% | 42% |

Incidents no single lever can fix (n = 23): the engine abstained on 11; mean failing minutes avoided: causal 4%, ML 2%.

Engine errors (crashes): 0.

Mean time per system (generate, discover, fit, recommend, verify): 11.6 s. Command: `uv run python -m causaltwin.evaluate.generalization --n 40 --seed 2000`
