"""Drive the dependency graph preflight through a fake GitHub CLI."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/check-dependency-graph.sh"


def run_probe(
    tmp_path: Path,
    responses: list[str],
    event: str = "pull_request",
    *,
    retry_seconds: str = "0",
    debug: str = "0",
) -> tuple[subprocess.CompletedProcess[str], str, list[str]]:
    """Each fake gh invocation consumes one response."""
    fake = tmp_path / "gh"
    fake.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state = Path(os.environ['FAKE_GH_STATE'])
responses = json.loads(state.read_text())
response = responses.pop(0)
state.write_text(json.dumps(responses))
if response.startswith('['):
    print(response)
    sys.exit(0)
if response == 'OK':
    print('[]')
    sys.exit(0)
if response == 'INVALID':
    print('<html>proxy error</html>')
    sys.exit(0)
print('{"message":"mocked GitHub API error"}', end='', flush=True)
print(response, file=sys.stderr)
sys.exit(1)
""")
    fake.chmod(0o755)

    state = tmp_path / "state.json"
    state.write_text(json.dumps(responses))
    output = tmp_path / "output"
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "FAKE_GH_STATE": str(state),
            "GITHUB_EVENT_NAME": event,
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_SHA": "a" * 40,
            "GITHUB_OUTPUT": str(output),
            "DEPENDENCY_GRAPH_RETRY_SECONDS": retry_seconds,
            "DEPENDENCY_GRAPH_DEBUG": debug,
        },
    )
    return (
        result,
        output.read_text() if output.exists() else "",
        json.loads(state.read_text()),
    )


def test_enabled_graph_passes(tmp_path: Path) -> None:
    result, output, remaining = run_probe(tmp_path, ["OK"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert output == "enabled=true\nstate=enabled\n"
    assert not remaining


@pytest.mark.parametrize("event", ["pull_request", "push", "schedule"])
@pytest.mark.parametrize(
    "answer",
    [
        "gh: Dependency graph is disabled. (HTTP 403)",
        "gh: Dependency graph is not enabled for this repository. (HTTP 403)",
    ],
)
def test_disabled_graph_is_advisory_only_on_prs(
    tmp_path: Path, event: str, answer: str
) -> None:
    result, output, remaining = run_probe(tmp_path, [answer], event)
    assert result.returncode == (0 if event == "pull_request" else 1)
    assert output == "enabled=false\nstate=disabled\n"
    assert (
        "::warning::" in result.stdout
        if event == "pull_request"
        else "::error::" in result.stdout
    )
    assert "https://github.com/owner/repo/settings/security_analysis" in result.stdout
    assert "Dependency graph -> Enable" in result.stdout
    assert answer not in result.stdout + result.stderr
    assert "mocked GitHub API error" not in result.stdout + result.stderr
    assert not remaining


@pytest.mark.parametrize(
    "error",
    [
        "gh: Forbidden (HTTP 403)",
        "gh: Resource not accessible by integration (HTTP 403)",
        "gh: Dependency review is not supported on this repository. (HTTP 403)",
        "gh: secondary rate limit (HTTP 403)",
        "gh: API rate limit exceeded (HTTP 403)",
        "gh: Too Many Requests (HTTP 429)",
        "gh: Bad Gateway (HTTP 502)",
        "gh: Dependency graph is disabled. (HTTP 503)",
        "gh: Service Unavailable (HTTP 503)",
        "read: connection reset by peer",
        "network connection refused",
        "gh: Not Found (HTTP 404)",
        "INVALID",
    ],
)
def test_inconclusive_errors_are_retried_then_fail_pull_requests(
    tmp_path: Path, error: str
) -> None:
    result, output, remaining = run_probe(tmp_path, [error, error, error])
    assert result.returncode == 1
    assert output == "enabled=unknown\nstate=unknown\n"
    assert "::error::Dependency graph status is unknown" in result.stdout
    assert "Dependency graph is disabled" not in result.stdout
    assert error not in result.stdout + result.stderr
    assert "mocked GitHub API error" not in result.stdout + result.stderr
    assert "<html>" not in result.stdout + result.stderr
    assert not remaining


@pytest.mark.parametrize("event", ["push", "schedule"])
def test_inconclusive_errors_also_fail_on_the_default_branch(
    tmp_path: Path, event: str
) -> None:
    result, output, remaining = run_probe(
        tmp_path, ["network connection refused"] * 3, event
    )
    assert result.returncode == 1
    assert output == "enabled=unknown\nstate=unknown\n"
    assert not remaining


def test_retry_can_recover(tmp_path: Path) -> None:
    result, output, remaining = run_probe(
        tmp_path,
        ["gh: Forbidden (HTTP 403)", "gh: Too Many Requests (HTTP 429)", "OK"],
        retry_seconds="0.01",
    )
    assert result.returncode == 0
    assert "enabled=true" in output
    assert not remaining


def test_debug_mode_exposes_the_raw_api_replies(tmp_path: Path) -> None:
    answer = "gh: Service Unavailable (HTTP 503)"
    result, output, remaining = run_probe(tmp_path, [answer] * 3, debug="1")
    assert result.returncode == 1
    assert result.stdout.count(answer) == 3
    assert result.stdout.count('{"message":"mocked GitHub API error"}') == 3
    assert output == "enabled=unknown\nstate=unknown\n"
    assert not remaining


def test_comparison_records(tmp_path):
    change = dict(
        change_type="added",
        manifest="uv.lock",
        ecosystem="pip",
        name="demo",
        version="1",
    )
    valid = json.dumps([change])
    for bad in [
        "[{}]",
        valid + "[]",
        json.dumps([change, change | {"version": None}]),
        json.dumps([change | {"change_type": "modified"}]),
    ]:
        result, output, left = run_probe(tmp_path, [bad] * 3)
        assert result.returncode and "state=unknown" in output and not left
    assert run_probe(tmp_path, [valid])[0].returncode == 0
