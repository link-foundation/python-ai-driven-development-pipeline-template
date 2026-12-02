"""Bounded retries for GitHub CLI calls with known replay behavior."""

import os
import re
import subprocess
import sys
import time
from typing import Literal

ATTEMPTS = 4
SERVER_ERROR = re.compile(r"\bHTTP\s+5\d{2}\b", re.IGNORECASE)
RATE_LIMIT = re.compile(r"\bHTTP\s+429\b|\brate limit exceeded\b", re.IGNORECASE)
CONNECTION_ERROR = re.compile(
    r"connection (?:reset|refused|aborted|timed out)|"
    r"i/o timeout|TLS handshake timeout|no such host|network is unreachable",
    re.IGNORECASE,
)
INCOMPLETE_REPLY = re.compile(r"unexpected end of JSON input", re.IGNORECASE)
READ_TIMEOUT = re.compile(
    r"\b(?:timeout|timed out|context deadline exceeded|EOF)\b", re.I
)


def run_gh(
    args: list[str], *, mode: Literal["read", "dispatch", "write"] = "write"
) -> subprocess.CompletedProcess[str]:
    """Retry transient reads and explicit server or connection failures on dispatch."""
    command = ["gh", *args]
    for attempt in range(1, ATTEMPTS + 1):
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        error = result.stderr or ""
        retry = mode != "write" and bool(
            SERVER_ERROR.search(error) or CONNECTION_ERROR.search(error)
        )
        if INCOMPLETE_REPLY.search(error):
            # gh may hide the HTTP status when the response body is empty.
            retry = mode == "read"
        if mode == "read":
            retry = retry or bool(
                RATE_LIMIT.search(error) or READ_TIMEOUT.search(error)
            )
        if not result.returncode or not retry or attempt == ATTEMPTS:
            return result
        if os.environ.get("GH_RETRY_DEBUG") == "1":
            print(
                f"GitHub CLI {mode} attempt {attempt}/{ATTEMPTS} failed; retrying",
                file=sys.stderr,
            )
        time.sleep(2 ** (attempt - 1))
    raise AssertionError("GitHub CLI retry loop did not return")
