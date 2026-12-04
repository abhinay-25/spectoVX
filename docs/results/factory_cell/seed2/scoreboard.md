# Impact scoreboard: factory_cell (24 incidents that hurt; seed 2)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 96% | 100% |
| Mean share of failing minutes avoided | 95% | 100% |
| Wrong lever (when it acted on a fixable incident) | 0% | 0% |
| Acted at all | 96% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 10.26 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| ambient_heatwave | 6 | 6 | 6 | 6 |
| dull_tool | 10 | 10 | 10 | 10 |
| pump_degradation | 8 | 8 | 7 | 8 |

Runtime: 272.8 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 2`
