# Impact scoreboard (17 incidents that hurt users; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 41% | 0% |
| Mean share of failing minutes avoided | 55% | -0% |
| Wrong lever (when it acted on a fixable incident) | 20% | 100% |
| Acted at all | 94% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 20.26 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 7 | 7 | 3 | 0 |
| cache_flush_storm | 4 | 4 | 1 | 0 |
| payment_provider_slowdown | 4 | 4 | 3 | 0 |
| traffic_surge | 2 | 1 | 0 | 0 |

Runtime: 392.7 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
