# Scalability: random systems, 3 per size

| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |
|---|---|---|---|---|---|---|
| 10 | 1.747 | 4.387 | 1.57 | 0.85 | 0.90 | 0.85 |
| 20 | 20.887 | 10.923 | 3.523 | 0.83 | 0.78 | 0.86 |
| 30 | 41.03 | 15.96 | 6.253 | 0.77 | 0.86 | 0.83 |
| 40 | 78.34 | 23.237 | 15.04 | 0.85 | 0.89 | 0.88 |

Machine: x86_64, Linux. History per system: 6018 minutes. Command: `uv run python -m causaltwin.evaluate.benchmark --sizes 10 20 30 40 --seeds 3`
