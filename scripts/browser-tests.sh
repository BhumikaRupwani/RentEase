#!/usr/bin/env bash
# All mutations run only against fresh, disposable local databases.
set -euo pipefail
cd "$(dirname "$0")/.."
run_smoke() (
  tmp="$(mktemp -d)"
  export DATABASE_URL="sqlite:///$tmp/test.db"
  export UPLOAD_DIR="$tmp/uploads"
  export ENVIRONMENT=test DEMO_SEED=true
  export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
  export BOOTSTRAP_ADMIN_EMAIL=admin@browser-test.invalid
  export BOOTSTRAP_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
  export RENTEASE_TEST_URL="http://127.0.0.1:8102"
  python -m uvicorn deploy.main:app --host 127.0.0.1 --port 8102 > "$tmp/server.log" 2>&1 &
  server=$!
  trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true; rm -rf "$tmp"' EXIT
  for i in {1..50}; do
    if curl -fsS "$RENTEASE_TEST_URL/api/v1/health" >/dev/null 2>&1; then
      python "$1"
      exit 0
    fi
    sleep .2
  done
  cat "$tmp/server.log"
  exit 1
)
run_smoke tests/browser_smoke.py
run_smoke tests/browser_v2_smoke.py

run_smoke tests/browser_v3_smoke.py
run_smoke tests/browser_v4_smoke.py
run_smoke tests/browser_v1_smoke.py
run_smoke tests/browser_owner_entry_smoke.py
