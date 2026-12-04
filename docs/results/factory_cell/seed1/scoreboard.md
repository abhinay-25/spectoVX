# Impact scoreboard: factory_cell (12 incidents that hurt; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 42% | 92% |
| Mean share of failing minutes avoided | 49% | 92% |
| Wrong lever (when it acted on a fixable incident) | 0% | 0% |
| Acted at all | 50% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 9.12 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| pump_degradation | 12 | 12 | 5 | 11 |

Runtime: 111.5 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
