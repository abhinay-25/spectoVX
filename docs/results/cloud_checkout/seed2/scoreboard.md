# Impact scoreboard: cloud_checkout (12 incidents that hurt; seed 2)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) | Granger root cause |
|---|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 8% | 42% | 50% |
| Mean share of failing minutes avoided | 47% | 45% | 51% |
| Wrong lever (when it acted on a fixable incident) | 0% | 46% | 46% |
| Acted at all | 92% | 100% | 100% |
| Abstained (handed back to humans) | 0% | — | — |
| Time to first recommendation | 18.16 s | — | — |

Monitoring protocol (each method consulted every 4 min for 40 min, at most 2 changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): causal engine prevented 25%, avoided 52% of failing minutes, wrong lever 9%.

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring | Granger prevented |
|---|---|---|---|---|---|---|
| bad_deploy_query | 4 | 4 | 1 | 4 | 2 | 4 |
| cache_flush_storm | 2 | 2 | 0 | 1 | 0 | 2 |
| payment_provider_slowdown | 1 | 1 | 0 | 0 | 1 | 0 |
| traffic_surge | 5 | 4 | 0 | 0 | 0 | 0 |

Runtime: 500.7 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 2`
