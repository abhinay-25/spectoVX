# Impact scoreboard: factory_cell (24 incidents that hurt; seed 2)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) | Granger root cause |
|---|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 96% | 100% | 100% |
| Mean share of failing minutes avoided | 95% | 100% | 100% |
| Wrong lever (when it acted on a fixable incident) | 0% | 0% | 0% |
| Acted at all | 96% | 100% | 100% |
| Abstained (handed back to humans) | 0% | — | — |
| Time to first recommendation | 8.73 s | — | — |

Monitoring protocol (each method consulted every 4 min for 40 min, at most 2 changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): causal engine prevented 100%, avoided 100% of failing minutes, wrong lever 0%.

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring | Granger prevented |
|---|---|---|---|---|---|---|
| ambient_heatwave | 6 | 6 | 6 | 6 | 6 | 6 |
| dull_tool | 10 | 10 | 10 | 10 | 10 | 10 |
| pump_degradation | 8 | 8 | 7 | 8 | 8 | 8 |

Runtime: 679.8 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 2`
