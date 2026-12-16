#!/usr/bin/env bash
# Keep npm's own retries and the caller's overall execution budget.
set -eu
log=$(mktemp)
trap 'rm -f "$log"' EXIT
for attempt in 1 2 3; do
  if "$@" >"$log" 2>&1; then
    cat "$log"
    exit 0
  else
    status=$?
  fi
  cat "$log" >&2
  if (( attempt == 3 )) || ! grep -Eq '^npm (error|ERR!) (code|errno) (ENETUNREACH|ECONNRESET|EAI_AGAIN|ETIMEDOUT|ECONNREFUSED|E502|E503|E504)$' "$log"; then
    exit "$status"
  fi
  echo "Transient npm failure on attempt $attempt, retrying" >&2
  sleep "$((attempt * 2))"
done
