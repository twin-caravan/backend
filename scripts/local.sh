#!/usr/bin/env bash
set -euo pipefail
mode=${1:-run}
case "$mode" in
    run|demo|demo-live|test|test-frontend|verify|preflight) ;;
    *) printf 'Usage: %s [run|demo|demo-live|test|test-frontend|verify|preflight]\n' "$0" >&2; exit 2 ;;
esac
backend=$(cd "$(dirname "$0")/.." && pwd)
if [[ ( $mode == run || $mode == preflight || $mode == demo-live ) && ${AI_PROVIDER:-} == gemini ]]; then
    if [[ -z ${GEMINI_API_KEY:-} && -r $backend/.gemini-key ]]; then
        IFS= read -r GEMINI_API_KEY < "$backend/.gemini-key" || true
    fi
    if [[ -z ${GEMINI_API_KEY:-} ]]; then
        printf 'Set GEMINI_API_KEY or put the key in %s/.gemini-key.\n' "$backend" >&2
        exit 2
    fi
elif [[ ( $mode == preflight || $mode == demo-live ) && ${AI_PROVIDER:-} != ollama && -z ${OPENAI_API_KEY:-} ]]; then
    printf 'Set OPENAI_API_KEY or choose AI_PROVIDER=ollama or gemini for %s.\n' "$mode" >&2
    exit 2
fi
ai=$(cd "$backend/../ai" && pwd)
python=${CARAVAN_PYTHON:-"$backend/.venv/bin/python"}
if [[ $mode == verify ]]; then
    unset OPENAI_API_KEY GEMINI_API_KEY AI_PROVIDER
    (cd "$ai" && "$python" -m unittest -v)
    (cd "$backend" && "$python" -m unittest -v)
    bash "$backend/scripts/local.sh" test
    bash "$backend/scripts/local.sh" test-frontend
    exit
fi
backend_port=${CARAVAN_BACKEND_PORT:-8080}
ai_port=${CARAVAN_AI_PORT:-8001}
if [[ $backend_port == "$ai_port" ]]; then
    printf 'Backend and AI must use different ports.\n' >&2
    exit 2
fi
backend_origin="http://127.0.0.1:$backend_port"
ai_origin="http://127.0.0.1:$ai_port"
# Check both ports before starting either service or opening a database.
"$python" - "$backend_port" "$ai_port" <<'PYTHON'
import socket
import sys

for port in map(int, sys.argv[1:]):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            sys.exit(f"Cannot bind local port {port}: {error}")
PYTHON
if [[ $mode == run ]]; then
    export AI_BASE_URL=${AI_BASE_URL:-"$ai_origin"}
else
    export AI_BASE_URL="$ai_origin"
fi
export BACKEND_ORIGIN="$backend_origin"
export AI_INTERNAL_KEY=${AI_INTERNAL_KEY:-$(openssl rand -hex 24)}
db_dir=
if [[ $mode != run ]]; then
    db_dir=$(mktemp -d)
    export CARAVAN_DB="$db_dir/test.sqlite3"
    if [[ $mode != preflight && $mode != demo-live ]]; then
        unset OPENAI_API_KEY GEMINI_API_KEY AI_PROVIDER
    fi
fi
(
    cd "$ai"
    if [[ ${AI_PROVIDER:-} == gemini ]]; then
        export GEMINI_API_KEY
    else
        unset GEMINI_API_KEY
    fi
    exec "$python" -m uvicorn main:app --host 127.0.0.1 --port "$ai_port"
) &
ai_pid=$!
(
    cd "$backend"
    unset GEMINI_API_KEY
    exec "$python" -m uvicorn main:app --host 127.0.0.1 --port "$backend_port"
) &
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
    if curl -fs --max-time 1 "$ai_origin/health" >/dev/null && curl -fs --max-time 1 "$backend_origin/health" >/dev/null; then
        case "$mode" in
            test) "$python" "$backend/smoke.py" ;;
            test-frontend) node "$backend/examples/frontend-flow.mjs" ;;
            preflight) "$python" "$ai/preflight.py" ;;
            demo|demo-live)
                printf 'Fresh demo ready at %s (Ctrl+C to stop).\n' "$backend_origin"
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
