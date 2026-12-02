### Fixed

- Retry transient GitHub CLI errors, preserve Lychee's live-link verdict, and report inconclusive Wayback lookups separately from missing snapshots.
- Keep checks for each main commit and run both code and documentation validation even when a push only changes one of them.
- Use the locked dependency audits to gate versioning and publication, and run all configured pre-commit hooks in CI.
- Rerun allocation-only GitHub Actions failures, select a compatible Python for CodeQL, and skip scheduled CodeQL TRAP caching.
