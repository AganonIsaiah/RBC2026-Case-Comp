.PHONY: demo test lint

# One command for a fresh clone: build the UI, then serve UI + API in mock mode on :8000.
demo:
	cd frontend && npm ci && npm run build
	POLYBOT_MODE=mock uv run polybot serve

test:
	POLYBOT_MODE=mock uv run pytest -q
	cd frontend && npm test

lint:
	uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run typecheck
