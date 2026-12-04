# Impact scoreboard: cloud_checkout (17 incidents that hurt; seed 3)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 29% | 6% |
| Mean share of failing minutes avoided | 39% | 1% |
| Wrong lever (when it acted on a fixable incident) | 0% | 88% |
| Acted at all | 53% | 100% |
| Abstained (handed back to humans) | 24% | — |
| Time to first recommendation | 13.74 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 2 | 2 | 1 | 0 |
| cache_flush_storm | 4 | 4 | 1 | 1 |
| payment_provider_slowdown | 9 | 9 | 3 | 0 |
| traffic_surge | 2 | 2 | 0 | 0 |

Runtime: 287.4 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 3`
