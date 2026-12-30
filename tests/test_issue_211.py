"""Execute the workflow gates against offline evidence."""

import json
import os
import subprocess

import pytest

from tests.workflow_budgets import read_yaml
from tests.workflow_helpers import ROOT, WORKFLOWS


def test_status_jobs():
    for path in WORKFLOWS.glob("*.yml"):
        jobs = read_yaml(path)["jobs"]
        if "pipeline-status" not in jobs:
            continue
        gate = jobs["pipeline-status"]
        required = gate["steps"][-1]["env"]["REQUIRED_JOBS"]
        assert set(gate["needs"]) == jobs.keys() - {"pipeline-status"}
        for name in gate["needs"]:
            assert name in required
            if "if" not in jobs[name]:
                assert name in required.replace("'", " ").split()
    jobs = read_yaml(WORKFLOWS / "workflows.yml")["jobs"]
    required = jobs["pipeline-status"]["steps"][-1]["env"]["REQUIRED_JOBS"]
    needs = {name: dict(result="success") for name in required.split()}
    for state in ("success", "skipped", None):
        if state:
            needs["actionlint"]["result"] = state
        else:
            del needs["actionlint"]
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/check-pipeline-status.sh")],
            env={
                **os.environ,
                "NEEDS_JSON": json.dumps(needs),
                "REQUIRED_JOBS": required,
            },
            timeout=5,
        )
        assert (result.returncode == 0) == (state == "success")


def test_security_policy():
    jobs = read_yaml(WORKFLOWS / "security.yml")["jobs"]
    review = jobs["dependency-review"]["steps"][-1]["with"]
    assert review["show-openssf-scorecard"] is True
    assert review["warn-on-openssf-scorecard-level"] == 0
    assert review["fail-on-severity"] == "high"
    code = jobs["codeql"]
    assert (
        code["env"]["CODEQL_EXTRACTOR_PYTHON_ENABLE_SITE"]
        == code["env"]["PYTHONNOUSERSITE"]
        == "1"
    )
    assert any("import gzip" in s.get("run", "") for s in code["steps"])
    assert any(
        "steps.analyze.outputs.sarif-id" in s.get("env", {}).get("SARIF_ID", "")
        for s in code["steps"]
    )


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "missing",
        "annotation",
        "artifact",
        "attestation",
        "digest",
        "conflict",
        "unreadable",
        "multiple",
        "wrong-type",
    ],
)
def test_manifest(case):
    step = read_yaml(WORKFLOWS / "release.yml")["jobs"]["docker-publish"]["steps"][-1]

    def image(arch, digit):
        return dict(
            mediaType="application/vnd.oci.image.manifest.v1+json",
            digest="sha256:" + digit * 64,
            platform=dict(os="linux", architecture=arch, variant="v8"),
        )

    amd, arm = image("amd64", "a"), image("arm64", "b")

    def index():
        return json.dumps(
            dict(
                schemaVersion=2,
                mediaType="application/vnd.oci.image.index.v1+json",
                manifests=[amd, arm],
            )
        )

    good = index()
    if case == "artifact":
        arm["artifactType"] = "example"
    if case == "wrong-type":
        arm["mediaType"] = "unknown"
    if case == "attestation":
        arm["annotations"] = {"vnd.docker.reference.type": "attestation-manifest"}
    if case == "conflict":
        arm["digest"] = amd["digest"]
    if case == "digest":
        del arm["digest"]
    if case in ("annotation", "missing"):
        arm = amd.copy()
        if case == "annotation":
            arm["annotations"] = {"example": "linux/arm64"}
    command = """docker() {
 [[ "$*" == *"inspect --raw"* ]] || return 1
 if [[ "$*" == *":latest" ]]; then echo "$LATEST"; [[ "$CASE" != unreadable ]]; else echo "$GOOD"; fi
}
""" + step["run"]
    result = subprocess.run(
        ["bash", "-c", command],
        env=dict(
            PATH=os.environ["PATH"],
            IMAGE="test",
            VERSION="1",
            CASE=case,
            GOOD=good,
            LATEST=index() * (2 if case == "multiple" else 1),
        ),
        timeout=5,
    )
    assert (result.returncode == 0) == (case == "valid")


def test_rotated_signer(tmp_path):
    for name, body in {
        "curl": "echo key",
        "gpg": """echo 'pub:::::::::'; echo 'fpr:::::::::ROTATED:'""",
    }.items():
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/prepare-codecov-signer.sh")],
        env=dict(
            PATH=f"{tmp_path}:{os.environ['PATH']}",
            RUNNER_TEMP=str(tmp_path),
            GITHUB_OUTPUT=str(tmp_path / "output"),
        ),
        timeout=5,
    )
    assert result.returncode and not (tmp_path / "output").exists()
