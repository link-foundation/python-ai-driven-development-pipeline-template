#!/usr/bin/env bash
# Preserve the lychee-action report/output contract without its installer.
set -euo pipefail
[[ "${LYCHEE_CHECK_DEBUG:-}" != 1 ]] || set -x

report=lychee/out.md
mkdir -p lychee
# Never mistake a previous report for a successful scan.
rm -f "$report"
exit_code=0
lychee --format markdown --output "$report" "$@" || exit_code=$?
echo "exit_code=$exit_code" >> "${GITHUB_OUTPUT:?}"

if [[ ! -s "$report" ]]; then
  echo "::error title=lychee scan::No report was produced (exit $exit_code). Check arguments or scanner errors."
  exit 1
fi
cat "$report"
cat "$report" >> "${GITHUB_STEP_SUMMARY:?}"

python3 "$(dirname "$0")/lychee_report.py" "$report" "$exit_code"
