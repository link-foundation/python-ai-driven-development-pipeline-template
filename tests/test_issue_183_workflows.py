"""Release, CodeQL, and hygiene policies for the issue 183 fixes."""

import json
import os
import subprocess

import pytest

from scripts.detect_code_changes import detect_change_types
from tests.workflow_budgets import read_yaml
from tests.workflow_helpers import ROOT, WORKFLOWS, job_condition, read_workflow

MAIN_PUSH = "(github.event_name == 'push' && github.ref == 'refs/heads/main')"


@pytest.mark.parametrize(
    ("changed", "required"),
    [
        ("docs/guide.md", {"lint", "test", "build"}),
        ("src/my_package/__init__.py", {"validate-docs"}),
    ],
)
def test_main_checks_current_tree_after_both_cross_category_failure_sequences(
    changed, required
):
    flags = detect_change_types([changed], event_name="push")
    workflow = read_workflow("release.yml")
    gate = read_yaml(WORKFLOWS / "release.yml")["jobs"]["pipeline-status"]
    for job in required:
        condition = job_condition(workflow, job)
        disabled = [flag for flag, value in flags.items() if not value]
        assert any(
            f"needs.detect-changes.outputs.{flag}" in condition for flag in disabled
        )
        assert f"{MAIN_PUSH} ||" in condition
    selected, fallback = gate["steps"][-1]["env"]["REQUIRED_JOBS"].split(" && '", 1)
    assert MAIN_PUSH in selected
    required_on_main = fallback.split("'", 1)[0].split()
    assert required <= set(required_on_main)
    for skipped in required:
        results = {
            job: {"result": "skipped" if job == skipped else "success"}
            for job in required_on_main
        }
        check = subprocess.run(
            ["bash", str(ROOT / "scripts/check-pipeline-status.sh")],
            env={
                **os.environ,
                "NEEDS_JSON": json.dumps(results),
                "REQUIRED_JOBS": " ".join(required_on_main),
            },
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        assert check.returncode == 1
        assert f"Failed jobs: {skipped}" in check.stdout


@pytest.mark.parametrize(
    ("verdict", "eligible"),
    [("success", True), ("failure", False), ("skipped", False), ("cancelled", False)],
)
def test_audit_success_is_required_for_all_package_and_container_writers(
    verdict, eligible
):
    pipeline = read_yaml(WORKFLOWS / "release.yml")["jobs"]
    security = read_yaml(WORKFLOWS / "security.yml")
    audit = read_yaml(WORKFLOWS / "dependency-audit.yml")
    assert (
        pipeline["dependency-audit"]["uses"]
        == security["jobs"]["dependency-audit"]["uses"]
    )
    assert security[True]["schedule"]
    assert audit["permissions"] == {"contents": "read"}
    assert set(audit["jobs"]) == {"python-audit", "npm-audit"}
    for check in ("lint", "test", "build"):
        assert "dependency-audit" not in pipeline[check]["needs"]
    for writer in (
        "auto-release",
        "manual-release",
        "docker-publish-config",
        "docker-publish-build",
        "docker-publish",
    ):
        job = pipeline[writer]
        assert "dependency-audit" in job["needs"]
        gate = next(
            line.strip().removesuffix(" &&")
            for line in job["if"].splitlines()
            if "needs.dependency-audit.result" in line
        )
        expression, expected = gate.split(" == ")
        assert expression == "needs.dependency-audit.result"
        assert (verdict == expected.strip("'")) is eligible


def test_codeql_uses_shared_extension_python_and_skips_scheduled_cache_writes():
    codeql = read_yaml(WORKFLOWS / "security.yml")["jobs"]["codeql"]
    setup = next(
        step
        for step in codeql["steps"]
        if step.get("name") == "Set up Python for CodeQL"
    )
    assert setup["if"] == "matrix.language == 'python'"
    assert setup["with"]["python-version"] == "3.14.10"
    assert codeql["env"]["LGTM_PYTHON_SETUP_VERSION"] == "3"
    assert (
        codeql["env"]["CODEQL_EXTRACTOR_PYTHON_OPTION_PYTHON_EXECUTABLE_NAME"]
        == "python3"
    )
    init = next(
        step for step in codeql["steps"] if step.get("name") == "Initialize CodeQL"
    )
    assert init["with"]["trap-caching"] == "${{ github.event_name != 'schedule' }}"


def test_markdown_changes_run_full_tree_pre_commit_hooks():
    pipeline = read_yaml(WORKFLOWS / "release.yml")["jobs"]
    hooks = pipeline["pre-commit"]
    assert "if" not in hooks
    assert "needs" not in hooks
    assert (
        "pipx run pre-commit==4.7.0 run --all-files --show-diff-on-failure"
        in hooks["steps"][-1]["run"]
    )
    assert "pre-commit" in pipeline["pipeline-status"]["needs"]
