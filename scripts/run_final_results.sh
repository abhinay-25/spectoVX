#!/usr/bin/env bash
# Produce every published result on the current commit. Resumable: a result already produced by this commit is
# skipped (each output folder records the commit that made it), so a restarted machine picks up where it stopped.
set -u
cd "$(dirname "$0")/../backend"
HEAD=$(git log -1 --format=%h -- src/causaltwin/engine src/causaltwin/sim src/causaltwin/evaluate ../specs ':!src/causaltwin/evaluate/benchmark.py')   # last commit that changed the engine, simulators or specs
OUT=../docs/results
done_by_head() { [ -f "$1/COMMIT" ] && [ "$(cat "$1/COMMIT")" = "$HEAD" ]; }

if [ "$(cat "$OUT/generalization.COMMIT" 2>/dev/null)" != "$HEAD" ]; then
  uv run python -m causaltwin.evaluate.generalization --n 40 --seed 2000 --out "$OUT" \
    && echo "$HEAD" > "$OUT/generalization.COMMIT"
fi
for run in cloud_checkout:1 cloud_checkout:2 cloud_checkout:3 factory_cell:1 factory_cell:2; do
  d=${run%%:*}; s=${run##*:}; dir="$OUT/$d/seed$s"
  done_by_head "$dir" && continue
  uv run python -m causaltwin.evaluate.scoreboard --domain "$d" --n 24 --seed "$s" --n-boot 10 --out "$dir" \
    && echo "$HEAD" > "$dir/COMMIT"
done
if [ "$(cat "$OUT/benchmark.COMMIT" 2>/dev/null)" != "$HEAD" ]; then
  uv run python -m causaltwin.evaluate.benchmark --sizes 10 20 30 40 --seeds 3 --out "$OUT" \
    && echo "$HEAD" > "$OUT/benchmark.COMMIT"
fi
for s in 5000 6000 7000; do   # second, independent generator: three seed blocks
  [ "$(cat "$OUT/generalization_hard_$s.COMMIT" 2>/dev/null)" = "$HEAD" ] && continue
  uv run python -m causaltwin.evaluate.generalization --generator hard --n 20 --seed "$s" --out "$OUT" \
    && echo "$HEAD" > "$OUT/generalization_hard_$s.COMMIT"
done
uv run python ../scripts/combine_hard.py > /dev/null
if [ "$(cat "$OUT/drift.COMMIT" 2>/dev/null)" != "$HEAD" ]; then
  uv run python ../scripts/measure_drift.py --n 30 && echo "$HEAD" > "$OUT/drift.COMMIT"
fi
echo "all results on $HEAD"
