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


def test_pedantic_audit_storage(tmp_path):
    workflow = yaml.safe_load((ROOT / ".github/workflows/workflows.yml").read_text())
    step = next(
        s for s in workflow["jobs"]["zizmor"]["steps"] if "pipx run" in s.get("run", "")
    )
    pipx = tmp_path / "pipx"
    pipx.write_text("""#!/bin/bash
set -eu
mkdir -p "$PIPX_HOME" "$PIPX_SHARED_LIBS" "$PIPX_BIN_DIR"
echo finding
exit 9
""")
    pipx.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "PIPX_HOME": "/proc/readonly",
        "ZIZMOR_VERSION": "1.32.0",
    }
    env.update(
        {
            k: str(v).replace("${{ runner.temp }}", str(tmp_path))
            for k, v in step["env"].items()
            if k != "GH_TOKEN"
        }
    )
    result = subprocess.run(
        ["bash", "-euc", step["run"]],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 9
    assert "finding" in result.stdout
    assert (tmp_path / "zizmor-pipx/shared").is_dir()
    assert (tmp_path / "zizmor-pipx/bin").is_dir()
