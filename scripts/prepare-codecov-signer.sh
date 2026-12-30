#!/usr/bin/env bash
# https://docs.codecov.com/docs/codecov-uploader
set -euo pipefail
fingerprint=27034E7FDB850E0BBC2C62FF806BB28AED779869
export GNUPGHOME
GNUPGHOME=$(mktemp -d "$RUNNER_TEMP/codecov.XXXXXXXX")
curl -fsSL --retry 2 https://keybase.io/codecovsecops/pgp_keys.asc > "$GNUPGHOME/key.asc"
actual=$(gpg --batch --with-colons --show-keys "$GNUPGHOME/key.asc" |
  awk -F: '$1=="pub" {primary=1} primary && $1=="fpr" {print $10; primary=0}')
if [[ "$actual" != "$fingerprint" ]]; then
  echo "::error::Unexpected Codecov signing key. Review the published fingerprint."
  exit 1
fi
gpg --batch --import "$GNUPGHOME/key.asc"
printf '%s:6:\n' "$fingerprint" | gpg --batch --import-ownertrust
# The uploader imports the key again. Permit updates only to the pinned key.
echo 'import-options merge-only' > "$GNUPGHOME/gpg.conf"
echo "home=$GNUPGHOME" >> "$GITHUB_OUTPUT"
