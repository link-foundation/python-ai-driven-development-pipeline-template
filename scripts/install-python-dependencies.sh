#!/usr/bin/env bash
# Install the locked extras. Dependency auditing can pass --no-install-project.
set -euo pipefail
python -m pip install --disable-pip-version-check pip==26.3 uv==0.13.8
uv sync --locked --all-extras "$@"
if [[ -n "${GITHUB_PATH:-}" ]]; then
  echo "$PWD/.venv/bin" >> "$GITHUB_PATH"
fi
