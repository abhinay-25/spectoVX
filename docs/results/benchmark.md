# Scalability: random systems, 3 per size

| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |
|---|---|---|---|---|---|---|
| 10 | 1.71 | 4.93 | 1.35 | 0.85 | 0.90 | 0.85 |
| 20 | 21.627 | 11.567 | 2.433 | 0.83 | 0.78 | 0.86 |
| 30 | 42.753 | 18.627 | 6.62 | 0.77 | 0.86 | 0.83 |
| 40 | 83.31 | 23.267 | 15.953 | 0.85 | 0.89 | 0.88 |

Machine: x86_64, Linux. History per system: 6018 minutes. Command: `uv run python -m causaltwin.evaluate.benchmark --sizes 10 20 30 40 --seeds 3`
