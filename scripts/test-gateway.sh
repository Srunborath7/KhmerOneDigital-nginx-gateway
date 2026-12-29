#!/usr/bin/env bash
# Test the gateway config before deploying it.
#   1. `nginx -t` on the rendered config
#   2. routing contract tests against stand-in upstreams (tests/)
# Exit 0 = safe to deploy. Touches nothing outside its own throwaway stack.
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE=(docker compose -f tests/docker-compose.test.yml)

cleanup() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    echo; echo "---- gateway logs (last 40 lines) ----"
    "${COMPOSE[@]}" logs --no-color --tail 40 gateway 2>/dev/null || true
  fi
  "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
  echo
  if [[ $code -eq 0 ]]; then echo "✅ GATEWAY TESTS PASSED"; else echo "❌ GATEWAY TESTS FAILED (exit $code)"; fi
  exit $code
}
trap cleanup EXIT

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true

echo "==> 1/2 nginx -t"
docker run --rm \
  -e SERVER_NAME=config-check.local -e NGINX_ENVSUBST_FILTER='^(SERVER_NAME|TRUSTED_PROXY_CIDR)$' -e TRUSTED_PROXY_CIDR=127.0.0.1/32 \
  -v "$PWD/templates:/etc/nginx/templates:ro" \
  -v "$PWD/snippets:/etc/nginx/snippets:ro" \
  nginx:1.27-alpine sh -c '/docker-entrypoint.d/20-envsubst-on-templates.sh >/dev/null && nginx -t'

echo "==> 2/2 routing contract tests"
"${COMPOSE[@]}" run --rm tests
