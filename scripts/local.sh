#!/usr/bin/env bash
set -euo pipefail
backend=$(cd "$(dirname "$0")/.." && pwd)
ai=$(cd "$backend/../ai" && pwd)
python=${CARAVAN_PYTHON:-"$backend/.venv/bin/python"}
export AI_INTERNAL_KEY=${AI_INTERNAL_KEY:-$(openssl rand -hex 24)}
if [[ ${1:-} == test ]]; then
    db_dir=$(mktemp -d)
    export CARAVAN_DB="$db_dir/test.sqlite3"
    unset OPENAI_API_KEY
fi
(cd "$ai" && exec "$python" -m uvicorn main:app --host 127.0.0.1 --port 8001) &
ai_pid=$!
(cd "$backend" && exec "$python" -m uvicorn main:app --host 127.0.0.1 --port 8080) &
backend_pid=$!
cleanup() { kill "$ai_pid" "$backend_pid" 2>/dev/null || true; }
trap cleanup EXIT
trap 'exit 130' INT TERM
for i in {1..30}; do
    kill -0 "$ai_pid" "$backend_pid"
    if curl -fs http://127.0.0.1:8001/health >/dev/null && curl -fs http://127.0.0.1:8080/health >/dev/null; then
        if [[ ${1:-} == test ]]; then
            "$python" "$backend/smoke.py"
        else
            wait "$backend_pid"
        fi
        exit
    fi
    sleep 0.25
done
exit 1
