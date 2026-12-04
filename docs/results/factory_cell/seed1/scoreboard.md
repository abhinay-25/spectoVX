# Impact scoreboard: factory_cell (12 incidents that hurt; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 42% | 92% |
| Mean share of failing minutes avoided | 49% | 92% |
| Wrong lever (when it acted on a fixable incident) | 0% | 0% |
| Acted at all | 50% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 9.33 s | — |

Monitoring protocol (each method consulted every 4 min for 40 min, at most 2 changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): causal engine prevented 92%, avoided 97% of failing minutes, wrong lever 0%.

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring |
|---|---|---|---|---|---|
| pump_degradation | 12 | 12 | 5 | 11 | 11 |

Runtime: 408.5 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
