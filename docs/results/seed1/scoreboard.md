# Impact scoreboard (17 incidents that hurt users; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 59% | 0% |
| Mean share of failing minutes avoided | 73% | -0% |
| Wrong lever (when it acted on a fixable incident) | 0% | 100% |
| Acted at all | 88% | 100% |
| Abstained (handed back to humans) | 6% | — |
| Time to first recommendation | 17.07 s | — |

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented |
|---|---|---|---|---|
| bad_deploy_query | 7 | 7 | 5 | 0 |
| cache_flush_storm | 4 | 4 | 2 | 0 |
| payment_provider_slowdown | 4 | 4 | 3 | 0 |
| traffic_surge | 2 | 1 | 0 | 0 |

Runtime: 331.5 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
