"""Rerun failures attributable to GitHub's hosted runner allocation."""

import json
import os
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .github_cli import run_gh
else:
    from github_cli import run_gh

MAX_ATTEMPTS = 3
PROBLEM_CONCLUSIONS = {
    "failure",
    "cancelled",
    "timed_out",
    "action_required",
    "stale",
    "startup_failure",
}
UNACQUIRED_MESSAGE = "was not acquired by Runner of type hosted"
# The status gate reports failures of its dependencies. Require its own
# diagnostic so an independent failure (checkout, script crash) blocks rerun.
GATE_DIAGNOSTICS = (
    "Failed jobs:",
    "No supersede accounts for these cancellations",
)


def github_json(endpoint: str, *, paginated: bool = False) -> Any:
    """Read JSON from the current repository's Actions or Checks API."""
    args = ["api", "--paginate", "--slurp"] if paginated else ["api"]
    result = run_gh([*args, endpoint], mode="read")
    result.check_returncode()
    return json.loads(result.stdout)


def annotation_messages(repo: str, job: dict) -> list[str]:
    """Get server-side annotations for a job's check run."""
    check_id = job["check_run_url"].rsplit("/", 1)[-1]
    if not check_id.isdecimal():
        msg = "Invalid check run ID"
        raise ValueError(msg)
    pages = github_json(
        f"{repo}/check-runs/{check_id}/annotations?per_page=100", paginated=True
    )
    return [annotation["message"] for page in pages for annotation in page]


def allocation_failures(repo: str, jobs: list[dict]) -> list[str]:
    """Return infrastructure failures only if they explain the entire failure."""
    unacquired = []
    for job in jobs:
        conclusion = job["conclusion"]
        if conclusion not in PROBLEM_CONCLUSIONS:
            continue
        if (
            conclusion in {"cancelled", "failure"}
            and job["runner_name"] in {None, ""}
            and job["steps"] == []
            and any(
                UNACQUIRED_MESSAGE in message
                for message in annotation_messages(repo, job)
            )
        ):
            unacquired.append(job["name"])
            continue
        if (
            job["name"] == "Pipeline Status"
            and conclusion == "failure"
            and any(
                any(diagnostic in message for diagnostic in GATE_DIAGNOSTICS)
                for message in annotation_messages(repo, job)
            )
        ):
            continue
        return []
    return unacquired


def rerun(repository: str, run: dict) -> None:
    """Rerun failed jobs once for the completed attempt described by the event."""
    run_id = int(run["id"])
    attempt = int(run["run_attempt"])
    if run["conclusion"] != "failure" or attempt >= MAX_ATTEMPTS:
        return
    repo = f"repos/{repository}"
    endpoint = f"{repo}/actions/runs/{run_id}"
    pages = github_json(
        f"{endpoint}/attempts/{attempt}/jobs?per_page=100", paginated=True
    )
    jobs = [job for page in pages for job in page["jobs"]]
    names = allocation_failures(repo, jobs)
    if not names:
        print("No rerun: runner allocation alone does not account for the failure.")
        return
    current = github_json(endpoint)
    if current["status"] != "completed" or current["run_attempt"] != attempt:
        print("No rerun: this run has already been restarted.")
        return
    print(
        f"Rerunning failed jobs for run {run_id}, attempt {attempt}: {', '.join(names)!r}"
    )
    # A transport error may hide a successful write. Let the server own retries.
    result = run_gh(["api", "--method", "POST", f"{endpoint}/rerun-failed-jobs"])
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")
    result.check_returncode()


def main() -> None:
    """Read the triggering run from the GitHub Actions event."""
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    rerun(os.environ["GITHUB_REPOSITORY"], event["workflow_run"])


if __name__ == "__main__":
    main()
