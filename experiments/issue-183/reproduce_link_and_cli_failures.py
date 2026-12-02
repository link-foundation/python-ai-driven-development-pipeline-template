"""Reproduce the reported link and gh behaviors against any checkout."""

import argparse
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class MissingPage(BaseHTTPRequestHandler):
    """Serve inconsistent HEAD and GET answers for the same URL."""

    def do_HEAD(self) -> None:  # noqa: N802
        self.send_response(200)
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(404)
        self.end_headers()

    def log_message(self, *_args) -> None:
        pass


def recheck(repo: Path, tmp: Path) -> None:
    """Observe whether a GET 404 is declared healthy by the recovery script."""
    with ThreadingHTTPServer(("127.0.0.1", 0), MissingPage) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        report = tmp / "report.md"
        report.write_text(
            "## Errors per input\n"
            f"* [503] <http://127.0.0.1:{server.server_port}/missing> | Rejected status code: 503\n"
        )
        output = tmp / "output"
        output.touch()
        try:
            subprocess.run(
                [sys.executable, "scripts/recheck_broken_links.py"],
                cwd=repo,
                env={
                    **os.environ,
                    "LYCHEE_OUTPUT": str(report),
                    "RECOVERED_OUTPUT": str(tmp / "recovered"),
                    "GITHUB_OUTPUT": str(output),
                    "RECHECK_BUDGET_SECONDS": "1",
                    "RECHECK_WAIT_MS": "20",
                },
                check=True,
                timeout=5,
            )
        finally:
            server.shutdown()
            thread.join()
    print(
        f"GET 404 reported as recovered: {'all_recovered=true' in output.read_text()}",
        flush=True,
    )


def wayback(repo: Path) -> None:
    """Compare a timeout with an empty archive result and inspect parsed URLs."""
    probe = """
from unittest.mock import patch
from check_web_archive import check_wayback_machine, extract_broken_urls
url = "https://example.com/deleted"
with patch("check_web_archive.fetch_json", side_effect=TimeoutError("mock outage")):
    outage = check_wayback_machine(url)
with patch("check_web_archive.fetch_json", return_value={"archived_snapshots": {}}):
    missing = check_wayback_machine(url)
print(f"Outage indistinguishable from missing: {outage == missing}")
print(extract_broken_urls('''
## Errors per input
* [404] <https://example.com/docs.> | Rejected status code: 404
* [404] <https://example.com/path(part)> | Rejected status code: 404
## Redirects per input
* https://example.com/old --[301]--> https://example.com/new
'''))
"""
    subprocess.run(
        [sys.executable, "-c", probe],
        cwd=repo,
        env={**os.environ, "PYTHONPATH": str(repo / "scripts")},
        check=True,
        timeout=5,
    )


def gh_retry(repo: Path, tmp: Path) -> None:
    """Simulate a single incomplete reply followed by a successful gh call."""
    gh = tmp / "gh"
    gh.write_text(
        "#!/bin/sh\n"
        'if [ ! -f "$RETRY_MARKER" ]; then\n'
        '  touch "$RETRY_MARKER"\n'
        '  echo "unexpected end of JSON input" >&2\n'
        "  exit 1\n"
        "fi\n"
        "printf '{\"retried\": true}\\n'\n"
    )
    gh.chmod(0o755)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from check_zizmor_compatibility import gh_json; print(gh_json('repos/example/test'))",
        ],
        cwd=repo,
        env={
            **os.environ,
            "PYTHONPATH": str(repo / "scripts"),
            "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
            "RETRY_MARKER": str(tmp / "attempt"),
        },
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    print(
        f"GitHub metadata read exit: {result.returncode} {result.stdout.strip()}",
        flush=True,
    )


def main() -> None:
    """Run all offline reproductions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    repo = parser.parse_args().checkout.resolve()
    with tempfile.TemporaryDirectory() as temp_dir:
        tmp = Path(temp_dir)
        recheck(repo, tmp)
        wayback(repo)
        gh_retry(repo, tmp)


if __name__ == "__main__":
    main()
