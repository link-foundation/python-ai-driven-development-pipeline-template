#!/usr/bin/env bash
# Probe the same API as dependency-review-action. A disabled repository setting
# is advisory on PRs, but main/scheduled runs require an administrator to fix it.
# A comparison must return an array. A 403 must explicitly say the graph is
# disabled to justify skipping review. Set DEPENDENCY_GRAPH_DEBUG=1 for tracing.
set -euo pipefail

repo="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
base="${GITHUB_BASE_SHA:-${GITHUB_SHA:?GITHUB_SHA is required}}"
head="${GITHUB_HEAD_SHA:-$GITHUB_SHA}"
retry_seconds="${DEPENDENCY_GRAPH_RETRY_SECONDS:-10}"
state=unknown
disabled_reply='^gh: (the )?dependency graph (is disabled|has been disabled|is not enabled)( (for|on) (this|the) repository)?[.!]? \(HTTP 403\)$'
diagnostic_file="$(mktemp)"
trap 'rm -f -- "$diagnostic_file"' EXIT

for attempt in 1 2 3; do
  status=0
  # gh can print an error body without a newline before its stderr diagnostic.
  response="$(gh api "repos/$repo/dependency-graph/compare/$base...$head" 2>"$diagnostic_file")" || status=$?
  if [ "${DEPENDENCY_GRAPH_DEBUG:-0}" = 1 ]; then
    printf '[dependency-graph] attempt %s: exit %s, response: %.500s, diagnostic: %.500s\n' \
      "$attempt" "$status" "$response" "$(<"$diagnostic_file")"
  fi
  if [ "$status" = 0 ] &&
    jq -es 'length == 1 and (.[0] | type == "array" and all(.[];
      (.change_type == "added" or .change_type == "removed") and
      all(.manifest, .ecosystem, .name, .version; type == "string")))' <<<"$response" >/dev/null 2>&1; then
    state=enabled
    break
  fi
  if [ "$status" != 0 ] && grep -Eiq "$disabled_reply" "$diagnostic_file"; then
    state=disabled
    break
  fi
  if [ "$attempt" -lt 3 ]; then
    echo "Dependency graph probe returned no definite answer (attempt $attempt/3); retrying."
    sleep "$retry_seconds"
    # Double the final delay while accepting the original sleep duration syntax.
    if [ "$attempt" -eq 2 ]; then
      sleep "$retry_seconds"
    fi
  fi
done

enabled=unknown
case "$state" in
  enabled) enabled=true ;;
  disabled) enabled=false ;;
esac
printf 'enabled=%s\nstate=%s\n' "$enabled" "$state" >> "${GITHUB_OUTPUT:-/dev/null}"

if [ "$state" = enabled ]; then
  echo "Dependency graph is enabled."
  exit 0
fi
if [ "$state" = disabled ]; then
  message="Dependency graph is disabled for $repo, so dependency review cannot run. A repository admin must enable it: https://github.com/$repo/settings/security_analysis -> Dependency graph -> Enable."
  if [ "${GITHUB_EVENT_NAME:-}" = pull_request ]; then
    echo "::warning::$message Skipping dependency review for this pull request."
    exit 0
  fi
else
  message="Dependency graph status is unknown for $repo after 3 attempts. Check that the workflow token has repository contents access and re-run the job. Set DEPENDENCY_GRAPH_DEBUG=1 to inspect API responses."
fi
echo "::error::$message"
exit 1
