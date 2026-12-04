# Impact scoreboard: cloud_checkout (20 incidents that hurt; seed 1)

| Metric | Causal engine | ML baseline (LightGBM + SHAP) | Granger root cause |
|---|---|---|---|
| Incidents prevented (≥90% of failing minutes avoided) | 65% | 0% | 0% |
| Mean share of failing minutes avoided | 69% | 0% | -105% |
| Wrong lever (when it acted on a fixable incident) | 11% | 100% | 80% |
| Acted at all | 90% | 100% | 100% |
| Abstained (handed back to humans) | 0% | — | — |
| Time to first recommendation | 18.69 s | — | — |

Monitoring protocol (each method consulted every 4 min for 40 min, at most 2 changes; the ML baseline proposes a fix whenever asked, so its row is the same as above): causal engine prevented 75%, avoided 77% of failing minutes, wrong lever 10%.

| Fault | Incidents | Fixable by one lever | Causal prevented | ML prevented | Causal prevented, monitoring | Granger prevented |
|---|---|---|---|---|---|---|
| bad_deploy_query | 8 | 8 | 5 | 0 | 5 | 0 |
| cache_flush_storm | 4 | 4 | 4 | 0 | 4 | 0 |
| payment_provider_slowdown | 7 | 7 | 4 | 0 | 5 | 0 |
| traffic_surge | 1 | 1 | 0 | 0 | 1 | 0 |

Runtime: 1258.8 s. Command: `uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed 1`
