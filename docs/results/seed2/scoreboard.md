# Impact scoreboard (16 incidents that hurt users; seed 2)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 19% | 31% |
| Mean share of failing minutes avoided | 45% | 44% |
| Wrong lever (when it acted on a fixable incident) | 0% | 33% |
| Acted at all | 81% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 30.47 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 5 | 5 | 2 | 3 |
| cache_flush_storm | 5 | 5 | 0 | 2 |
| payment_provider_slowdown | 2 | 2 | 1 | 0 |
| traffic_surge | 4 | 3 | 0 | 0 |

Runtime: 1240.3 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 2`
