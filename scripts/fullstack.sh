#!/usr/bin/env bash
# Demo orchestrator. Native mode expects an already provisioned development database.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
export PYTHONPATH="backend${PYTHONPATH:+:$PYTHONPATH}"

case "${1:-}" in
  up)
    [[ -f .env ]] || python -m scripts.local_env
    docker compose up --build -d
    docker compose exec -T api .venv/bin/python -m scripts.dev seed-full --if-empty
    printf '%s\n' 'Synthetic workspace: http://127.0.0.1:5173'
    ;;
  down)
    docker compose down
    ;;
  native)
    uv sync --locked
    [[ -d frontend/node_modules ]] || npm ci --prefix frontend
    export NSU_RDS3_MOCK_PORT="${NSU_RDS3_MOCK_PORT:-5301}"
    uv run --locked python -m scripts.config_check demo
    uv run --locked python -m scripts.dev seed-full --if-empty
    pids=()
    cleanup() { if (("${#pids[@]}")); then kill "${pids[@]}" 2>/dev/null || true; wait "${pids[@]}" 2>/dev/null || true; fi; }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 5310 --no-access-log & pids+=("$!")
    uv run --locked python -m app.jobs.worker & pids+=("$!")
    uv run --locked python -m app.integrations.rds3.mock_server --port "$NSU_RDS3_MOCK_PORT" & pids+=("$!")
    (cd frontend && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173) & pids+=("$!")
    wait -n
    ;;
  *)
    printf '%s\n' 'Usage: scripts/fullstack.sh up|down|native' >&2
    exit 2
    ;;
esac
