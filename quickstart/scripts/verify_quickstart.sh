#!/bin/sh
set -eu

FRONTEND_URL="${FRONTEND_URL:-http://localhost:55173}"
BACKEND_URL="${BACKEND_URL:-http://localhost:55172}"

echo "Checking frontend: ${FRONTEND_URL}"
curl -fsS -I "${FRONTEND_URL}" >/dev/null

echo "Checking backend health: ${BACKEND_URL}/api/v1/health"
curl -fsS "${BACKEND_URL}/api/v1/health"
echo

echo "Checking job catalog size..."
curl -fsS "${BACKEND_URL}/api/v1/jobs" \
  | python -c 'import sys,json; data=json.load(sys.stdin); print("jobs_api_count", len(data.get("data", [])))'

echo "Checking matchable job catalog size..."
curl -fsS "${BACKEND_URL}/api/v1/matches/jobs" \
  | python -c 'import sys,json; data=json.load(sys.stdin); count=len(data.get("data", [])); print("matchable_jobs_api_count", count); assert count >= 320, f"expected at least 320 matchable jobs, got {count}"'

echo "Checking panorama graph size..."
curl -fsS "${BACKEND_URL}/api/v1/graph/panorama?scope=all" \
  | python -c 'import sys,json; data=json.load(sys.stdin); print("panorama_nodes", len(data.get("nodes", []))); print("panorama_edges", len(data.get("edges", [])))'

echo "Quickstart verification passed."
