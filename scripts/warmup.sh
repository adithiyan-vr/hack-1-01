#!/usr/bin/env bash
set -euo pipefail
BASE_URL="${1:-http://localhost:8000}"

echo "Warming up $BASE_URL ..."
curl -fsS "$BASE_URL/health" >/dev/null
curl -fsS "$BASE_URL/api/v1/market/status" >/dev/null
curl -fsS "$BASE_URL/api/v1/market/indices" >/dev/null
curl -fsS "$BASE_URL/api/v1/market/movers" >/dev/null
curl -fsS "$BASE_URL/api/v1/market/quote/RELIANCE.NS" >/dev/null

if [ -n "${CRON_SECRET:-}" ]; then
  echo "Triggering due forecast resolution..."
  curl -fsS -X POST -H "X-Cron-Secret: $CRON_SECRET" "$BASE_URL/api/v1/internal/forecasts/resolve" >/dev/null
fi
echo "Warm-up OK"
