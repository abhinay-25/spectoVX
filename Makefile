.PHONY: test dev-api dev-web lint demo-seed
test:
	cd backend && uv run pytest
	pnpm -C web typecheck
dev-api:
	cd backend && uv run uvicorn causaltwin.api.main:app --reload --port 8000
dev-web:
	pnpm -C web dev
lint:
	cd backend && uv run ruff check src tests
	pnpm -C web lint
demo-seed:
	cd backend && uv run python -m causaltwin.sim.domains.cloud_checkout --scenario payment_slowdown_dinner --out ../.cache/demo.csv

.PHONY: test-slow scoreboard record truth
test-slow:
	cd backend && uv run pytest -m slow
scoreboard:
	cd backend && for s in 1 2 3; do uv run python -m causaltwin.evaluate.scoreboard --n 24 --seed $$s --out ../docs/results/seed$$s; done
record:
	cd backend && uv run python ../scripts/record_session.py
truth:
	cd backend && uv run python -m causaltwin.evaluate.truth_score --n-boot 20
