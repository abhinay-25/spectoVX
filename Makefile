.PHONY: test test-slow lint dev-api dev-web results readme record measure
test:
	cd backend && uv run pytest
	pnpm -C web typecheck
test-slow:
	cd backend && uv run pytest -m slow
lint:
	cd backend && uv run ruff check src tests ../scripts
	pnpm -C web lint
dev-api:
	cd backend && uv run uvicorn causaltwin.api.main:app --reload --port 8000
dev-web:
	VITE_API_MODE=live pnpm -C web dev
# every published result on one commit (2-3 h on 2 cores; resumable), then the README tables
results:
	scripts/run_final_results.sh
readme:
	python3 scripts/update_readme_results.py
# re-record the session the web app replays when no backend is running
record:
	cd backend && uv run python ../scripts/record_session.py
# numbers for the submission's AI checklist
measure:
	cd backend && uv run python ../scripts/measure_ai_checklist.py
