# Hard systems: 59 systems from the second generator, 3 seed blocks

Each system has a random mix of heavy-tailed noise, interactions and thresholds, delays up to 5 steps, feedback loops, a regime change, extreme scales, missing data, and 30 s or hourly steps (sim/domains/hard_system.py, written separately from the first generator and the engine).

| Seed block | Systems | Crashes | Ancestral precision | Recall | Causal: prevented | ML: prevented | Causal: minutes avoided | ML: minutes avoided |
|---|---|---|---|---|---|---|---|---|
| 5000 | 20 | 0 | 0.91 | 0.75 | 25% | 10% | 42% | 22% |
| 6000 | 19 | 0 | 0.94 | 0.85 | 32% | 16% | 34% | 18% |
| 7000 | 20 | 0 | 0.94 | 0.81 | 20% | 15% | 34% | 30% |
| **All** | 59 | 0 | 0.93 | 0.81 | 25% | 14% | 37% | 24% |

95% bootstrap intervals over systems: causal prevented 15%–37%, ML prevented 5%–22%, difference +5% to +20%; ancestral precision 0.91–0.95.

Closed loop (scoreboard rules: act, observe 4 minutes, learn, act again), all incidents, including those no single lever can fix (there the engine is expected to abstain).

By trait (systems with the complication vs without):

| Trait | n with | Ancestral precision with / without | Causal prevented with / without | ML prevented with / without |
|---|---|---|---|---|
| feedback | 33 | 0.96 / 0.90 | 18% / 35% | 9% / 19% |
| heavy tails | 28 | 0.90 / 0.96 | 25% / 26% | 18% / 10% |
| interactions | 24 | 0.92 / 0.94 | 21% / 29% | 8% / 17% |
| long delays | 31 | 0.93 / 0.93 | 32% / 18% | 16% / 11% |
| missing | 25 | 0.93 / 0.93 | 36% / 18% | 16% / 12% |
| regime change | 36 | 0.92 / 0.95 | 28% / 22% | 14% / 13% |
| scales | 29 | 0.91 / 0.95 | 24% / 27% | 14% / 13% |
| time step | 30 | 0.90 / 0.96 | 23% / 28% | 13% / 14% |
