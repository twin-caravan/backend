#!/usr/bin/env bash
set -euo pipefail
mode=${1:-run}
case "$mode" in
    run|demo|test|test-frontend|preflight) ;;
    *) printf 'Usage: %s [run|demo|test|test-frontend|preflight]\n' "$0" >&2; exit 2 ;;
esac
if [[ $mode == preflight && -z ${OPENAI_API_KEY:-} ]]; then
    printf 'OPENAI_API_KEY is required for live preflight.\n' >&2
    exit 2
fi
backend=$(cd "$(dirname "$0")/.." && pwd)
ai=$(cd "$backend/../ai" && pwd)
python=${CARAVAN_PYTHON:-"$backend/.venv/bin/python"}
export AI_INTERNAL_KEY=${AI_INTERNAL_KEY:-$(openssl rand -hex 24)}
db_dir=
if [[ $mode != run ]]; then
    db_dir=$(mktemp -d)
    export CARAVAN_DB="$db_dir/test.sqlite3"
    if [[ $mode != preflight ]]; then unset OPENAI_API_KEY; fi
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
    kill -0 "$ai_pid" "$backend_pid"
    if curl -fs http://127.0.0.1:8001/health >/dev/null && curl -fs http://127.0.0.1:8080/health >/dev/null; then
        case "$mode" in
            test) "$python" "$backend/smoke.py" ;;
            test-frontend) BACKEND_ORIGIN=http://127.0.0.1:8080 node "$backend/examples/frontend-flow.mjs" ;;
            preflight) AI_BASE_URL=http://127.0.0.1:8001 "$python" "$ai/preflight.py" ;;
            demo)
                printf 'Fresh demo ready at http://127.0.0.1:8080 (Ctrl+C to stop).\n'
                wait "$backend_pid"
                ;;
            run) wait "$backend_pid" ;;
        esac
        exit
    fi
    sleep 0.25
done
exit 1
