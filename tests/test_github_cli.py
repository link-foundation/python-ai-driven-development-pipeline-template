"""Regression cases for GitHub CLI transport and replay behavior."""

import subprocess
from unittest.mock import Mock

import pytest

from scripts import github_cli
from scripts.check_zizmor_compatibility import gh_json
from scripts.version_and_commit import dispatch_release_retry


@pytest.mark.parametrize(
    "error",
    [
        "gh: Bad gateway (HTTP 502)",
        "HTTP 429",
        "connection reset by peer",
        "request timeout",
        "unexpected end of JSON input",
    ],
)
def test_zizmor_metadata_reads_retry(monkeypatch, error):
    run = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 1, "", error),
            subprocess.CompletedProcess([], 0, '{"retried": true}', ""),
        ]
    )
    wait = Mock()
    monkeypatch.setattr(github_cli.subprocess, "run", run)
    monkeypatch.setattr(github_cli.time, "sleep", wait)
    assert gh_json("repos/zizmorcore/zizmor/releases/latest") == {"retried": True}
    assert run.call_count == 2
    wait.assert_called_once_with(1)


@pytest.mark.parametrize(
    ("error", "retries"),
    [
        ("HTTP 503", True),
        ("connection refused", True),
        ("unexpected end of JSON input", False),
        ("HTTP 429", False),
        ("HTTP 403", False),
    ],
)
def test_release_dispatch_retries_only_explicit_transport_failures(
    monkeypatch, tmp_path, error, retries
):
    output = tmp_path / "output"
    monkeypatch.setenv("GH_TOKEN", "mock-token")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    run = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 1, "", error),
            subprocess.CompletedProcess([], 0, "", ""),
        ]
    )
    monkeypatch.setattr(github_cli.subprocess, "run", run)
    monkeypatch.setattr(github_cli.time, "sleep", Mock())
    if retries:
        dispatch_release_retry("patch", "unchanged input")
        assert run.call_count == 2
        assert run.call_args_list[0] == run.call_args_list[1]
        assert output.read_text() == "release_deferred=true\n"
    else:
        with pytest.raises(subprocess.CalledProcessError):
            dispatch_release_retry("patch", "unchanged input")
        assert run.call_count == 1
        assert not output.exists()


@pytest.mark.parametrize(("error", "attempts"), [("HTTP 503", 4), ("HTTP 404", 1)])
def test_retry_limit_and_backoff(monkeypatch, error, attempts):
    run = Mock(return_value=subprocess.CompletedProcess([], 1, "", error))
    wait = Mock()
    monkeypatch.setattr(github_cli.subprocess, "run", run)
    monkeypatch.setattr(github_cli.time, "sleep", wait)
    with pytest.raises(subprocess.CalledProcessError):
        gh_json("repos/owner/repo")
    assert run.call_count == attempts
    assert [call.args[0] for call in wait.call_args_list] == [1, 2, 4][: attempts - 1]
