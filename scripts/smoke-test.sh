#!/usr/bin/env bash
# Quick check that the app answers (run while server is up)
set -e
BASE="${1:-http://127.0.0.1:8080}"
CJ="$(mktemp)"
trap 'rm -f "$CJ"' EXIT

echo "Testing $BASE ..."
for path in / /captain/login /admin/login /live; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "$BASE$path")
  echo "  GET $path -> $code"
done

echo "Captain login PIN 1001 ..."
curl -s -c "$CJ" -b "$CJ" -X POST "$BASE/captain/login" -d "pin=1001" -o /dev/null -w "  POST login -> %{http_code}\n"
code=$(curl -s -b "$CJ" -o /dev/null -w "%{http_code}" "$BASE/captain")
echo "  GET /captain (logged in) -> $code"
code=$(curl -s -b "$CJ" -o /dev/null -w "%{http_code}" "$BASE/logout")
echo "  GET /logout -> $code"
code=$(curl -s -b "$CJ" -o /dev/null -w "%{http_code}" "$BASE/captain")
echo "  GET /captain (after logout) -> $code (expect 303 then login if not logged in)"
echo "Done."