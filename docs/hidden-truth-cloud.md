# Hidden ground truth: cloud checkout simulator

For humans and `causaltwin.evaluate` only. The engine never reads this. Source: `sim/domains/cloud_checkout.py`.
One step = 1 minute. Self-loops (autocorrelation) are excluded from scoring.

## True causal edges (source → target, lag in minutes)
| Source | Target | Lag | Note |
|---|---|---|---|
| campaign_start | traffic_rps | 0 | surge decays over ~25 min |
| traffic_rps | web_cpu_pct | 0 | |
| web_replicas | web_cpu_pct | 0 | more pods, less CPU each (negative) |
| web_cpu_pct | web_replicas | 2 | autoscaler feedback loop (hysteresis 40–70%) |
| cache_ttl_s | cache_hit_rate | 1 | saturating |
| cache_flush | cache_hit_rate | 0 | recovers over ~7 min |
| traffic_rps | db_latency_ms | 1 | |
| cache_hit_rate | db_latency_ms | 1 | negative |
| db_pool_size | db_latency_ms | 1 | negative, sharp near saturation |
| deploy | db_latency_ms | 3 | bad deploys only (delayed cause) |
| db_latency_ms | db_pool_size | 3 | on-call reaction (history window only) |
| traffic_rps | payment_latency_ms | 1 | |
| payment_replicas | payment_latency_ms | 1 | negative |
| provider_degradation | payment_latency_ms | 0 | |
| payment_latency_ms | payment_replicas | 3 | on-call reaction (history window only) |
| web_cpu_pct, db_latency_ms, payment_latency_ms | p99_latency_ms | 0 | |
| p99_latency_ms | error_rate_pct | 1 | |
| db_latency_ms | error_rate_pct | 1 | |
| host_contention (latent) | web_cpu_pct, db_latency_ms | 0 | hidden factor, not exported |

## Faults and the levers that truly mitigate them
| Fault | Observable event | Correct levers |
|---|---|---|
| payment_provider_slowdown | provider_degradation | payment_replicas |
| bad_deploy_query | deploy (effect +3 min) | db_pool_size, cache_ttl_s |
| cache_flush_storm | cache_flush every 8 min | db_pool_size |
| traffic_surge | campaign_start | payment_replicas, db_pool_size, web_replicas |
| host_contention_burst | none (hidden) | web_replicas (partial) |

## Scenario mechanics
- History: 3 days (4320 steps) with 9 random past incidents at lunch/dinner peaks.
- Humans: random config retunes and reactive on-call scaling during history; change freeze after the
  "evening config" (4 h before the fault); no human action in the live window (engineer just paged).
- Evening config per scenario (ttl, pool, payment replicas): payment demo (300, 60, 5) healthy except payment;
  bad_deploy and cache_storm (300, 40, 5) with tight DB headroom.

## Measured (3 Dec, seed defaults)
| Scenario | Failure share in the 120 steps after history |
|---|---|
| payment_slowdown_dinner | 37.5% (p99 hovers ~800–900 ms for 75 min) |
| bad_deploy | 60.8% |
| cache_storm | 48.3% |
Right fix check: do(payment_replicas=10) at fault start removes the payment failure; do(web_replicas=30) does not.
Finding: corr(payment_replicas, failing) in raw history = −0.10, so the reactive on-call loop does not by itself
make the right lever look bad; the autoscaler loop (web_replicas) is the strong trap.
