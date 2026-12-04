# Impact scoreboard: cloud_checkout (20 incidents that hurt; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 65% | 0% |
| Mean share of failing minutes avoided | 69% | 0% |
| Wrong lever (when it acted on a fixable incident) | 11% | 100% |
| Acted at all | 90% | 100% |
| Abstained (handed back to humans) | 0% | — |
| Time to first recommendation | 27.63 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 8 | 8 | 5 | 0 |
| cache_flush_storm | 4 | 4 | 4 | 0 |
| payment_provider_slowdown | 7 | 7 | 4 | 0 |
| traffic_surge | 1 | 1 | 0 | 0 |

Runtime: 580.1 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
