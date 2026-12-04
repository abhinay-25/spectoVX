# Scalability: random systems, 3 per size

| Variables | Discovery (s) | Model fit (s) | Recommendation (s) | Precision | Recall | Ancestral precision |
|---|---|---|---|---|---|---|
| 10 | 1.92 | 5.35 | 1.56 | 0.85 | 0.90 | 0.85 |
| 20 | 22.077 | 11.37 | 2.447 | 0.83 | 0.78 | 0.86 |
| 30 | 43.277 | 18.087 | 6.59 | 0.77 | 0.86 | 0.83 |
| 40 | 85.127 | 24.343 | 16.0 | 0.85 | 0.89 | 0.88 |

Machine: x86_64, Linux. History per system: 6018 minutes. Command: `uv run python -m causaltwin.evaluate.benchmark --sizes 10 20 30 40 --seeds 3`
