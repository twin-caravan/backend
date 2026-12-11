#!/usr/bin/env bash
set -euo pipefail
mode=${1:-run}
case "$mode" in
    run|demo|demo-live|test|test-frontend|verify|preflight) ;;
    *) printf 'Usage: %s [run|demo|demo-live|test|test-frontend|verify|preflight]\n' "$0" >&2; exit 2 ;;
esac
if [[ ( $mode == preflight || $mode == demo-live ) && ${AI_PROVIDER:-} != ollama && -z ${OPENAI_API_KEY:-} ]]; then
    printf 'Set OPENAI_API_KEY or AI_PROVIDER=ollama for %s.\n' "$mode" >&2
    exit 2
fi
backend=$(cd "$(dirname "$0")/.." && pwd)
ai=$(cd "$backend/../ai" && pwd)
python=${CARAVAN_PYTHON:-"$backend/.venv/bin/python"}
if [[ $mode == verify ]]; then
    unset OPENAI_API_KEY AI_PROVIDER
    (cd "$ai" && "$python" -m unittest -v)
    (cd "$backend" && "$python" -m unittest -v)
    bash "$backend/scripts/local.sh" test
    bash "$backend/scripts/local.sh" test-frontend
    exit
fi
# Check both ports before starting either service or opening a database.
"$python" - <<'PYTHON'
import socket
import sys

for port in (8001, 8080):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            sys.exit(f"Cannot bind local port {port}: {error}")
PYTHON
export AI_INTERNAL_KEY=${AI_INTERNAL_KEY:-$(openssl rand -hex 24)}
db_dir=
if [[ $mode != run ]]; then
    db_dir=$(mktemp -d)
    export CARAVAN_DB="$db_dir/test.sqlite3"
    if [[ $mode != preflight && $mode != demo-live ]]; then
        unset OPENAI_API_KEY AI_PROVIDER
    fi
    export AI_BASE_URL=http://127.0.0.1:8001
fi
(cd "$ai" && exec "$python" -m uvicorn main:app --host 127.0.0.1 --port 8001) &
ai_pid=$!
(cd "$backend" && exec "$python" -m uvicorn main:app --host 127.0.0.1 --port 8080) &
backend_pid=$!
cleanup() {
    kill "$ai_pid" "$backend_pid" 2>/dev/null || true
    wait "$ai_pid" "$backend_pid" 2>/dev/null || true
    if [[ -n ${db_dir:-} ]]; then
        rm -f "$CARAVAN_DB" "$CARAVAN_DB-journal" "$CARAVAN_DB-wal" "$CARAVAN_DB-shm"
        rmdir "$db_dir"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
for i in {1..30}; do
    if ! kill -0 "$ai_pid" "$backend_pid" 2>/dev/null; then
        printf 'A local server exited during startup.\n' >&2
        exit 1
    fi
    if curl -fs --max-time 1 http://127.0.0.1:8001/health >/dev/null && curl -fs --max-time 1 http://127.0.0.1:8080/health >/dev/null; then
        case "$mode" in
            test) "$python" "$backend/smoke.py" ;;
            test-frontend) BACKEND_ORIGIN=http://127.0.0.1:8080 node "$backend/examples/frontend-flow.mjs" ;;
            preflight) AI_BASE_URL=http://127.0.0.1:8001 "$python" "$ai/preflight.py" ;;
            demo|demo-live)
                printf 'Fresh demo ready at http://127.0.0.1:8080 (Ctrl+C to stop).\n'
                wait "$backend_pid"
                ;;
            run) wait "$backend_pid" ;;
        esac
        exit
    fi
    sleep 0.25
done
printf 'Local servers did not become ready.\n' >&2
exit 1
