# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- scriv-insert-here -->

## [0.1.3] - 2026-12-04

### Fixed

- Skip the redundant editable project build when bootstrapping Python dependency audits.
- Run code checks for lockfile, Dockerfile, and requirements-only changes.
- Disable CodeQL TRAP caching across all events and resolve the Security report upload action from the checkout.
- Fail dependency review preflight after inconclusive API responses and only skip PR reviews when GitHub confirms the graph is disabled.
- Retry brief gaps in same-run artifact availability during discovery and download.

## [0.1.2] - 2026-12-02

### Fixed

- Retry transient GitHub CLI errors, preserve Lychee's live-link verdict, and report inconclusive Wayback lookups separately from missing snapshots.
- Keep checks for each main commit and run both code and documentation validation even when a push only changes one of them.
- Use the locked dependency audits to gate versioning and publication, and run all configured pre-commit hooks in CI.
- Rerun allocation-only GitHub Actions failures, select a compatible Python for CodeQL, and skip scheduled CodeQL TRAP caching.

## [0.1.1] - 2026-11-21

### Fixed

- Preserve existing changelog fragments during manual release preparation.
- Run pipeline checks for JavaScript-only CI helper changes.

## [0.1.0] - 2025-01-XX

### Added

- Initial project structure
- Basic example functions (add, multiply, delay)
- Comprehensive test suite with pytest
- Code quality tools (ruff, mypy)
- Pre-commit hooks configuration
- GitHub Actions CI/CD pipeline
- Scriv for changelog management (similar to Changesets)
- Release automation (PyPI + GitHub releases)
- Template structure for AI-driven Python development
