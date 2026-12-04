# Impact scoreboard: cloud_checkout (17 incidents that hurt; seed 3)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) |
|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 29% | 6% |
| Mean share of failing minutes avoided | 39% | 1% |
| Wrong lever (when it acted on a fixable incident) | 0% | 88% |
| Acted at all | 53% | 100% |
| Abstained (handed back to humans) | 24% | — |
| Time to first recommendation | 15.42 s | — |

Monitoring protocol (each method consulted every 4 min for 40 min, at most 2 changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): causal engine prevented 35%, avoided 58% of failing minutes, wrong lever 0%.

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring |
|---|---|---|---|---|---|
| bad_deploy_query | 2 | 2 | 1 | 0 | 1 |
| cache_flush_storm | 4 | 4 | 1 | 1 | 1 |
| payment_provider_slowdown | 9 | 9 | 3 | 0 | 4 |
| traffic_surge | 2 | 2 | 0 | 0 | 0 |

Runtime: 798.0 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 3`
