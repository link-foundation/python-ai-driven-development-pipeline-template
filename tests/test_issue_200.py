"""CI installation and update policies."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_independent_actions_updates():
    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
    actions = next(
        item for item in updates if item["package-ecosystem"] == "github-actions"
    )
    assert "groups" not in actions
    assert actions["cooldown"]["default-days"] == 7


@pytest.mark.parametrize(
    "code,success,count",
    [("ENETUNREACH", True, 2), ("EAI_AGAIN", False, 3), ("EUSAGE", False, 1)],
)
def test_install_retry(tmp_path, code, success, count):
    npm = tmp_path / "npm"
    npm.write_text(f"""#!/bin/bash
echo "$*" >> calls
if [[ -f failed && {int(success)} == 1 ]]; then exit 0; fi
touch failed
echo "npm error code {code}" >&2
exit 17
""")
    npm.chmod(0o755)
    (tmp_path / "sleep").symlink_to("/bin/true")
    result = subprocess.run(
        ["bash", ROOT / "scripts/retry-npm.sh", "npm", "ci", "--ignore-scripts"],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == (0 if success else 17)
    assert code in result.stderr
    assert (tmp_path / "calls").read_text().splitlines() == [
        "ci --ignore-scripts"
    ] * count


def test_pedantic_audit_isolated_installer():
    workflow = yaml.safe_load((ROOT / ".github/workflows/workflows.yml").read_text())
    regular, pedantic = [
        s
        for s in workflow["jobs"]["zizmor"]["steps"]
        if s.get("uses", "").startswith("zizmorcore/")
    ]
    assert regular["uses"] == pedantic["uses"]
    assert pedantic["with"] == regular["with"] | dict(
        inputs=".github/workflows",
        persona="pedantic",
        **{"min-confidence": "high", "min-severity": "high", "online-audits": True},
    )
    assert pedantic["timeout-minutes"] * 60 == 240
