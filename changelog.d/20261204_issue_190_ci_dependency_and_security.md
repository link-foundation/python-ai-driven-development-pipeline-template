### Fixed

- Skip the redundant editable project build when bootstrapping Python dependency audits.
- Run code checks for lockfile, Dockerfile, and requirements-only changes.
- Disable CodeQL TRAP caching across all events and resolve the Security report upload action from the checkout.
- Fail dependency review preflight after inconclusive API responses and only skip PR reviews when GitHub confirms the graph is disabled.
- Retry brief gaps in same-run artifact availability during discovery and download.
