#!/usr/bin/env bash
# A completed upload can still produce an unusable stored analysis.
set -euo pipefail
id="${SARIF_ID:?Missing CodeQL upload ID}"
sha="${GITHUB_SHA:?}"
[[ "$id" =~ ^[a-zA-Z0-9-]+$ ]] || exit 1
if ! gh api --paginate "repos/${GITHUB_REPOSITORY:?}/code-scanning/analyses?sarif_id=$id" |
  jq -es --arg id "$id" --arg sha "$sha" '
    length > 0 and all(.[]; type == "array" and length > 0 and
      all(.[]; .sarif_id == $id and .commit_sha == $sha and .error == ""))
  ' >/dev/null; then
  echo "::error::Missing, mismatched or failed stored CodeQL analysis for upload $id"
  exit 1
fi
