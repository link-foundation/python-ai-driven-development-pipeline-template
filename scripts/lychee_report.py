"""Read failure entries from Lychee Markdown reports."""

import re
from collections.abc import Iterator

SECTION = re.compile(r"^##\s+(.+?)\s*$")
PER_INPUT_SECTIONS = ("Errors per input", "Timeouts per input")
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
