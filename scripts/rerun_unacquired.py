"""Rerun failures attributable to GitHub's hosted runner allocation."""

import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

if __package__:
    from .github_cli import run_gh
else:
    from github_cli import run_gh

MAX_ATTEMPTS = 3
UNACQUIRED_MESSAGE = "was not acquired by Runner of type hosted"
# The status gate reports failures of its dependencies. Require its own
# diagnostic so an independent failure (checkout, script crash) blocks rerun.
GATE_STEPS = {
    "Check aggregate pipeline status",
    "Fail the run when a required job was cancelled or failed",
}
JOB_LIST = r"[A-Za-z_][A-Za-z0-9_-]*(?:, [A-Za-z_][A-Za-z0-9_-]*)*"
GATE_DIAGNOSTIC = re.compile(
    rf"Failed jobs: {JOB_LIST}|{JOB_LIST}\. No supersede accounts for these cancellations \(see the reasons above\)\."
)


def aggregate_failure(repo, job):
    unsuccessful = [
        step
        for step in job["steps"]
        if step.get("conclusion") not in ("success", "skipped")
    ]
    return (
        len(unsuccessful) == 1
        and unsuccessful[0].get("name") in GATE_STEPS
        and unsuccessful[0].get("conclusion") == "failure"
        and any(
            GATE_DIAGNOSTIC.fullmatch(message)
            for message in annotation_messages(repo, job)
        )
    )


def complete_jobs(pages):
    if not pages:
        return []
    count = pages[0].get("total_count")
    if (
        type(count) is not int
        or count <= 0
        or any(
            type(page.get("total_count")) is not int or page["total_count"] != count
            for page in pages
        )
    ):
        return []
    jobs = [job for page in pages for job in page["jobs"]]
    ids = [job.get("id") for job in jobs]
    if (
        len(jobs) != count
        or not all(type(i) is int and i > 0 for i in ids)
        or len(set(ids)) != count
    ):
        return []
    return jobs


def newest_run(repo, run):
    if not all(
        run.get(key) for key in ("workflow_id", "head_branch", "event", "head_sha")
    ):
        return False
    query = urlencode(dict(branch=run["head_branch"], event=run["event"], per_page=1))
    data = github_json(
        f"{repo}/actions/workflows/{int(run['workflow_id'])}/runs?{query}"
    )
    rows = data.get("workflow_runs") if isinstance(data, dict) else None
    return (
        isinstance(rows, list)
        and len(rows) == 1
        and isinstance(rows[0], dict)
        and all(
            rows[0].get(k) == run[k]
            for k in ("id", "head_sha", "workflow_id", "event", "head_branch")
        )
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
        if conclusion in {"success", "skipped", "neutral"}:
            continue
        if (
            conclusion in {"cancelled", "failure"}
            and job["runner_name"] in {None, ""}
            and job.get("runner_id") in (None, 0)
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
            and aggregate_failure(repo, job)
        ):
            continue
        if (
            conclusion in {"cancelled", "timed_out", "failure"}
            and job["steps"] == []
            and job.get("runner_group_name") == "GitHub Actions"
            and type(job.get("runner_id")) is int
            and job["runner_id"] > 0
            and job.get("runner_name") == f"GitHub Actions {job['runner_id']}"
            and any(
                re.fullmatch(
                    r"The job has exceeded the maximum execution time of (?:\d+[hms])+",
                    m,
                )
                for m in annotation_messages(repo, job)
            )
        ):
            print(
                f"Assigned hosted runner timeout with no recorded steps for {job['name']!r}"
            )
            if job["name"] == "Test (Python 3.15)":
                unacquired.append(job["name"])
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
    jobs = complete_jobs(pages)
    if not jobs:
        print("No rerun: incomplete or inconsistent job pages.")
        return
    names = allocation_failures(repo, jobs)
    if not names:
        print("No rerun: runner allocation alone does not account for the failure.")
        return
    if not newest_run(repo, run):
        print("No rerun: cannot confirm this is the newest workflow run.")
        return
    if run["event"] == "push" or any(
        job.get("runner_id") and job["name"] in names for job in jobs
    ):
        branch = quote(run["head_branch"], safe="")
        head = github_json(f"{repo}/branches/{branch}")
        if head.get("commit", {}).get("sha") != run["head_sha"]:
            print("No rerun: branch head has changed.")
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
