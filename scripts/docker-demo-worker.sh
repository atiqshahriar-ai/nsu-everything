#!/usr/bin/env sh
# The fictional source and its connector share the worker container's loopback.
set -eu

.venv/bin/python -m app.integrations.rds3.mock_server --port "$NSU_RDS3_MOCK_PORT" &
source_pid=$!
.venv/bin/python -m app.jobs.worker &
worker_pid=$!

stop() {
  kill "$worker_pid" "$source_pid" 2>/dev/null || true
  wait "$worker_pid" "$source_pid" 2>/dev/null || true
}
trap stop EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wait "$worker_pid"
