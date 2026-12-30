"""Read failure entries from Lychee Markdown reports."""

import re
from collections.abc import Iterator

SECTION = re.compile(r"^##\s+(.+?)\s*$")
PER_INPUT_SECTIONS = ("Errors per input", "Timeouts per input", "Unknown per input")
ENTRY = re.compile(
    r"^\s*[*-]\s+\[([^\]]+)\]\s+(?:<([^>]+)>|([^\s|<>]+))"
    r"(?:\s+\(at [^)]*\))?\s*\|?\s*(.*)$"
)


def failure_lines(report: str) -> Iterator[str]:
    """Yield lines from error and timeout sections, or a legacy unsectioned report."""
    lines = report.splitlines()
    has_sections = any(
        heading and heading[1].endswith(" per input")
        for heading in map(SECTION.match, lines)
    )
    selected = not has_sections
    for line in lines:
        if heading := SECTION.match(line):
            selected = not has_sections or heading[1] in PER_INPUT_SECTIONS
        if selected:
            yield line


def failure_entry(line: str) -> tuple[str, str, str] | None:
    """Return a status, verbatim angle-bracketed target, and diagnostic."""
    if match := ENTRY.match(line):
        marker, bracketed, bare, detail = match.groups()
        return marker.strip(), bracketed or bare.rstrip(".,;!?)"), detail.strip()
    return None


def validate_report(report, exit_code):
    """Compare counts before URL filtering, retries or deduplication."""
    counts = {}
    for line in report.splitlines():
        row = re.fullmatch(
            r"\|\s*[^\w|]*?(Total|Errors|Timeouts|Unknown)\s*\|\s*([^|]*)\|.*",
            line.strip(),
        )
        if row:
            value = row[2].strip()
            if row[1] in counts or not value.isdecimal():
                raise ValueError("Invalid Lychee summary count")
            counts[row[1]] = int(value)
    total = counts.pop("Total", 0)
    failed = sum(counts.values())
    entries = sum(1 for line in failure_lines(report) if failure_entry(line))
    if (
        not total
        or failed > total
        or failed != entries
        or exit_code != ("2" if failed else "0")
    ):
        raise ValueError(
            f"Inconsistent Lychee report (total {total}, failures {failed}, entries {entries}, exit {exit_code})"
        )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    validate_report(Path(sys.argv[1]).read_text(), sys.argv[2])
