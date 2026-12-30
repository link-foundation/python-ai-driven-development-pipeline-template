"""Mock the Actions and Checks APIs for hosted runner recovery."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from scripts import rerun_unacquired as recovery
from tests.workflow_budgets import read_yaml
from tests.workflow_helpers import WORKFLOWS

RUN = {
    "workflow_id": 42,
    "head_sha": "abc",
    "head_branch": "main",
    "event": "push",
    "id": 123,
    "run_attempt": 1,
    "conclusion": "failure",
}
ENDPOINT = "repos/owner/repo/actions/runs/123"


def job(name, check_id, *, conclusion="failure", runner="", steps=None):
    return {
        "name": name,
        "id": check_id,
        "check_run_url": f"https://api.github.com/check-runs/{check_id}",
        "conclusion": conclusion,
        "runner_name": runner,
        "steps": [] if steps is None else steps,
    }


@pytest.mark.parametrize(
    (
        "extra",
        "allocation_annotation",
        "gate_annotation",
        "current_attempt",
        "should_rerun",
    ),
    [
        (None, True, True, 1, True),
        (None, False, True, 1, False),
        (None, True, False, 1, False),
        (None, True, True, 2, False),
        (
            job("Tests", 3, runner="runner", steps=[{"conclusion": "failure"}]),
            True,
            True,
            1,
            False,
        ),
        (
            job("Cancelled pending tests", 3, conclusion="cancelled"),
            True,
            True,
            1,
            False,
        ),
    ],
)
def test_only_confirmed_unacquired_jobs_are_rerun(
    monkeypatch,
    extra,
    allocation_annotation,
    gate_annotation,
    current_attempt,
    should_rerun,
):
    test_jobs = [job("Test (Python 3.15)", 1, conclusion="cancelled")]
    gate = job(
        "Pipeline Status",
        2,
        runner="runner",
        steps=[{"name": "Check aggregate pipeline status", "conclusion": "failure"}],
    )
    job_pages = [{"jobs": test_jobs}, {"jobs": [gate, *([extra] if extra else [])]}]
    for page in job_pages:
        page["total_count"] = 2 + int(extra is not None)
    replies = {
        "repos/owner/repo/branches/main": {"commit": {"sha": RUN["head_sha"]}},
        "repos/owner/repo/actions/workflows/42/runs?branch=main&event=push&per_page=1": {
            "workflow_runs": [RUN]
        },
        f"{ENDPOINT}/attempts/1/jobs?per_page=100": job_pages,
        f"{ENDPOINT}": {"status": "completed", "run_attempt": current_attempt},
        "repos/owner/repo/check-runs/1/annotations?per_page=100": [
            [
                {
                    "message": "The job was not acquired by Runner of type hosted even after multiple attempts"
                }
            ]
        ]
        if allocation_annotation
        else [[]],
        "repos/owner/repo/check-runs/2/annotations?per_page=100": [
            [
                {
                    "message": "test. No supersede accounts for these cancellations (see the reasons above)."
                }
            ]
        ]
        if gate_annotation
        else [[{"message": "Unexpected checkout error"}]],
        "repos/owner/repo/check-runs/3/annotations?per_page=100": [[]],
    }

    def run(args, *, mode="write"):
        if mode == "write":
            assert args == ["api", "--method", "POST", f"{ENDPOINT}/rerun-failed-jobs"]
            return subprocess.CompletedProcess(args, 0, "", "")
        if "/annotations?" in args[-1] or "/jobs?" in args[-1]:
            assert args[:3] == ["api", "--paginate", "--slurp"]
        return subprocess.CompletedProcess(args, 0, json.dumps(replies[args[-1]]), "")

    mocked_run = Mock(side_effect=run)
    monkeypatch.setattr(recovery, "run_gh", mocked_run)
    recovery.rerun("owner/repo", RUN)
    writes = [
        call for call in mocked_run.call_args_list if call.kwargs.get("mode") != "read"
    ]
    assert len(writes) == int(should_rerun)


@pytest.mark.parametrize(
    "event",
    [{"run_attempt": 3}, {"conclusion": "cancelled"}, {"conclusion": "success"}],
)
def test_attempt_limit_and_conclusion_guard(monkeypatch, event):
    cli = Mock()
    monkeypatch.setattr(recovery, "run_gh", cli)
    recovery.rerun("owner/repo", RUN | event)
    cli.assert_not_called()


def test_recovery_workflow_checks_out_only_trusted_default_branch():
    workflow = read_yaml(WORKFLOWS / "rerun-unacquired.yml")
    trigger = workflow[True]["workflow_run"]
    assert trigger["types"] == ["completed"]
    push_or_pr = set()
    for path in WORKFLOWS.glob("*.yml"):
        entry = read_yaml(path)
        if {"push", "pull_request"} & entry[True].keys():
            push_or_pr.add(entry["name"])
    assert set(trigger["workflows"]) == push_or_pr
    assert workflow["permissions"] == {}
    rerun = workflow["jobs"]["rerun"]
    assert "run_attempt < 3" in rerun["if"]
    assert rerun["permissions"] == {
        "actions": "write",
        "checks": "read",
        "contents": "read",
    }
    assert rerun["steps"][0]["with"] == {
        "ref": "${{ github.sha }}",
        "persist-credentials": False,
    }


@pytest.mark.parametrize(
    "pages",
    [
        [dict(total_count=2, jobs=[dict(id=1)])],
        [dict(total_count=2, jobs=[dict(id=1), dict(id=1)])],
        [
            dict(total_count=1, jobs=[dict(id=1)]),
            dict(total_count=2, jobs=[dict(id=2)]),
        ],
    ],
)
def test_partial_job_pages(pages):
    assert not recovery.complete_jobs(pages)


@pytest.mark.parametrize(
    "rows", [[], [RUN | dict(id=124)], [RUN | dict(head_sha="old")]]
)
def test_superseded(monkeypatch, rows):
    monkeypatch.setattr(recovery, "github_json", lambda _: dict(workflow_runs=rows))
    assert not recovery.newest_run("repo", RUN)


def test_runner_evidence(monkeypatch, capsys):
    test = job("Test (Python 3.15)", 1)
    messages = [recovery.UNACQUIRED_MESSAGE]
    monkeypatch.setattr(
        recovery, "annotation_messages", lambda _, j: j.get("annotations", messages)
    )
    assert not recovery.allocation_failures("repo", [test | dict(runner_id=42)])
    failed = dict(name="Check aggregate pipeline status", conclusion="failure")
    checkout = failed | dict(name="checkout")
    gate = job("Pipeline Status", 2, runner="runner") | dict(
        annotations=["Failed jobs: test"]
    )
    for steps in ([checkout], [failed, checkout], [failed]):
        assert bool(
            recovery.allocation_failures("repo", [test, gate | dict(steps=steps)])
        ) == (steps == [failed])
    assert not recovery.allocation_failures(
        "repo",
        [test, gate | dict(steps=[failed], annotations=["other Failed jobs: test"])],
    )
    assigned = test | dict(
        runner_id=42,
        runner_name="GitHub Actions 42",
        runner_group_name="GitHub Actions",
        conclusion="cancelled",
    )
    assert not recovery.allocation_failures("repo", [assigned])
    messages[:] = ["The job has exceeded the maximum execution time of 30m0s"]
    assert recovery.allocation_failures("repo", [assigned])
    assert "Assigned hosted runner timeout" in capsys.readouterr().out
    for other in [
        dict(name="Publish"),
        dict(steps=[failed]),
        dict(runner_group_name="self-hosted"),
    ]:
        assert not recovery.allocation_failures("repo", [assigned | other])


def test_branch_advanced_before_next_run(monkeypatch):
    cli = Mock()
    monkeypatch.setattr(recovery, "run_gh", cli)
    monkeypatch.setattr(
        recovery,
        "github_json",
        Mock(
            side_effect=[
                [dict(total_count=1, jobs=[job("Test", 1)])],
                [[dict(message=recovery.UNACQUIRED_MESSAGE)]],
                dict(workflow_runs=[RUN]),
                dict(commit=dict(sha="newer")),
            ]
        ),
    )
    recovery.rerun("owner/repo", RUN)
    cli.assert_not_called()
