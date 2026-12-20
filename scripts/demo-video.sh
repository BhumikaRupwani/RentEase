#!/usr/bin/env bash
# Create a silent screenshot-based walkthrough of an actual isolated local demo.
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(realpath -m "${1:-test-results/RentEase_Demo.mp4}")"
mkdir -p "$(dirname "$out")"
tmp="$(mktemp -d)"
export DATABASE_URL="sqlite:///$tmp/demo.db" ENVIRONMENT=test DEMO_SEED=true
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export RENTEASE_DEMO_FRAMES="$tmp/frames"
unset BOOTSTRAP_ADMIN_EMAIL BOOTSTRAP_ADMIN_PASSWORD
mkdir -p "$RENTEASE_DEMO_FRAMES"
python -m uvicorn deploy.main:app --host 127.0.0.1 --port 8103 >"$tmp/server.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true; rm -rf "$tmp"' EXIT
for i in {1..50}; do
    if curl -fsS http://127.0.0.1:8103/api/v1/health >/dev/null 2>&1; then break; fi
    sleep .2
done
python scripts/capture_demo.py
list="$tmp/frames.txt"
for frame in "$RENTEASE_DEMO_FRAMES"/*.png; do
    printf "file '%s'\nduration 4\n" "$frame"
done >"$list"
printf "file '%s'\n" "$frame" >>"$list"
ffmpeg -hide_banner -loglevel error -y -f concat -safe 0 -i "$list" -vf "fps=24,format=yuv420p" -c:v libx264 -pix_fmt yuv420p -crf 21 -movflags +faststart "$out"
echo "Demo saved to $out"
