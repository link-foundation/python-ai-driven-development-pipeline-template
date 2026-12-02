"""Evaluate real concurrency policies and status gates on main and PR refs."""

from __future__ import annotations

import json
import os
import re
import subprocess

import pytest

from tests.workflow_helpers import (
    ROOT,
    WORKFLOWS,
    read_workflow,
    workflow_job_block,
    workflow_job_names,
)

WRITERS = {
    "release.yml": {
        "auto-release",
        "manual-release",
        "docker-publish-config",
        "docker-publish-build",
        "docker-publish",
    },
    "docs.yml": {"deploy"},
}


PR_SYNC = (
    "${{ github.event_name == 'pull_request' && github.event.action == 'synchronize' }}"
)
CHECK_KEY = (
    "${{ (github.event_name == 'pull_request' && github.event.action == 'synchronize' && github.ref)"
    " || (github.event_name == 'push' && github.sha) || github.run_id }}"
)


@pytest.mark.parametrize(
    ("event", "action", "cancels"),
    [
        ("push", "", False),
        ("pull_request", "synchronize", True),
        ("pull_request", "opened", False),
        ("pull_request", "ready_for_review", False),
        ("workflow_dispatch", "", False),
        ("schedule", "", False),
    ],
)
def test_all_job_policies(event, action, cancels, tmp_path):
    """Check identity isolation and evaluate cancellation policies on actual workflows."""
    event_path = tmp_path / "event.json"
    event_path.write_text(json.dumps({"action": action}))
    ref = "refs/pull/143/head" if event == "pull_request" else "refs/heads/main"
    for path in sorted(WORKFLOWS.glob("*.yml")):
        if path.name in {"rerun-unacquired.yml", "dependency-audit.yml"}:
            continue  # The recovery job and reusable jobs use their caller's own policies.
        workflow = path.read_text()
        assert "\nconcurrency:\n" not in workflow.split("\njobs:\n")[0]
        if "pull_request:" in workflow:
            assert "ready_for_review" in workflow
        jobs = set(workflow_job_names(workflow)) - {"pipeline-status"}
        writers = WRITERS.get(path.name, set())
        groups = set()
        for job in jobs:
            block = workflow_job_block(workflow, job)
            if job in writers:
                assert "group: main-writer-${{ github.repository }}-main" in block
                assert "cancel-in-progress: false" in block
                assert "queue: max" in block
                continue
            assert f"cancel-in-progress: {PR_SYNC}" in block
            group = re.search(r"^      group: (.+)$", block, re.MULTILINE)[1]
            assert CHECK_KEY in group
            assert group not in groups
            groups.add(group)
            assert job in group or (
                job == "artifact-roundtrip" and "artifacts" in group
            )
            if "matrix:" in block:
                matrix = block.split("      matrix:\n", 1)[1].split("    steps:", 1)[0]
                axes = re.findall(r"^        ([a-z-]+):", matrix, re.MULTILINE)
                assert all(f"matrix.{axis}" in group for axis in axes)

        for sample, expected in ((set(jobs) - writers, cancels), (writers, False)):
            if not sample:
                continue
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/check-pipeline-status.sh")],
                env={
                    **os.environ,
                    "WORKFLOW_FILE": str(path),
                    "GITHUB_EVENT_NAME": event,
                    "GITHUB_EVENT_PATH": str(event_path),
                    "HEAD_REF": ref,
                    "RUN_SHA": "a" * 40,
                    "BRANCH_HEAD_SHA": "b" * 40,
                    "NEEDS_JSON": json.dumps(
                        {job: {"result": "cancelled"} for job in sample}
                    ),
                },
                text=True,
                capture_output=True,
                check=False,
                timeout=10,
            )
            assert result.returncode == (0 if expected else 1), result.stdout


def test_pages_build_has_no_configuration_writes():
    """Only the serialized deploy job may configure the Pages site."""
    workflow = read_workflow("docs.yml")
    build = workflow_job_block(workflow, "build")
    deploy = workflow_job_block(workflow, "deploy")
    assert "pages: write" not in build
    assert "configure-pages" not in build
    assert "configure-pages" in deploy
    assert "needs: [build]" in deploy
