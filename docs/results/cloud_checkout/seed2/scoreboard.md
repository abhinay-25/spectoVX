# Impact scoreboard: cloud_checkout (12 incidents that hurt; seed 2)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 0% | 42% |
| Mean share of failing minutes avoided | 43% | 45% |
| Wrong lever (when it acted on a fixable incident) | 0% | 46% |
| Acted at all | 92% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 19.47 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 4 | 4 | 0 | 4 |
| cache_flush_storm | 2 | 2 | 0 | 1 |
| payment_provider_slowdown | 1 | 1 | 0 | 0 |
| traffic_surge | 5 | 4 | 0 | 0 |

Runtime: 248.8 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 2`
