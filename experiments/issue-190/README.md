# CI dependency and security regressions

[#190](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/190)
requires all four sub-issues in
[PR #191](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/pull/191).
The PR description includes a separate closing reference for the parent and
each sub-issue. The issues and PR had no comments or reviews at the start of
the investigation, and the four sub-issues had no nested issues.

| Requirement | Cause and implementation | Verification |
| --- | --- | --- |
| [#186](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/186). Skip the editable build during audit bootstrap while keeping locked extras, docs requirements, isolated target and auditor environments, and streamed findings. | CI and Security both call the same reusable audit workflow. Its first sync installed an extra editable copy before the script installed the package into its audit target. The workflow now opts into uv's existing `--no-install-project` flag through the shared installer. Putting a separate uv bootstrap in the audit job would duplicate tool pins. | `test_audit_dependencies.py` verifies both installer modes, selection of the audit mode, the isolated installs, exported lock constraints, and output streaming. |
| [#187](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/187). Activate code checks for lockfile-only, extensionless build inputs, and pip requirements changes while preserving full-range, NUL-delimited comparisons and documentation exclusions. | The extension list dropped all three inputs. Adding names or extensions would cover the reported files and require maintenance for each new build input. The classifier instead uses its existing path exclusions for every changed file. This also makes the log agree with the gate. | `test_detect_code_changes.py` checks each input independently through real Git comparisons for PRs and pushes, root and `python/` classification, and the existing full-range, excluded-path, rename, and Git error cases. |
| [#188](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/188). Eliminate multiple writers per immutable TRAP cache key, including a second attempt of the same default-branch push. | CodeQL uses its CLI version, language, and SHA for the default-branch cache key. Filtering only by event or serializing jobs still allows a second writer. Filtering on attempt one would leave distinct runs of the same SHA to account for. Setting the init input to literal `false` disables caching for every run of both language jobs. | The workflow regression requires an unconditional false input that applies on both attempts of the same default-branch push. Hosted Security checks exercise both analyzers. |
| [#189](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/189). Confirm a successful comparison before enabling review, fail inconclusive responses after bounded retries on every event, and skip on PRs only for a confirmed disabled setting. Give administrators instructions on main and scheduled failures. Raw response tracing is opt-in. Preserve independent lockfile audits. | A plain HTTP 403 can come from missing permissions. The old code treated it as a disabled graph and also returned success for inconclusive PR probes. The probe now validates the comparison array, retries ambiguous responses up to three times, and requires a 403 with an explicit disabled-graph message before marking the setting disabled. Applying a strict flag to the old probe would still misclassify 403s. The existing dependency-review action starts only after the positive probe. | `test_check_dependency_graph.py` mocks plain and permission-related 403s, 429, 503, connection reset, a malformed successful response, an explicitly disabled setting, recovery, success, and debug output. The live comparison endpoint was also checked for this repository. |
| [#189](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/issues/189). Use `./.github/actions/artifact` for the Security report upload and run actionlint against the entire workflow tree. | The report job already checks out the source and can use the requested workspace-relative syntax. GitHub.com also supports the self-repository `$/` syntax with a recent runner. Other workflows use it intentionally, including jobs without checkout. | The Security workflow regression verifies checkout precedes the upload and checks the requested action path. |

The official uv partial-install option and CodeQL's init input cover their
respective use cases directly. Git already supplies the complete path list and
dependency-review-action supplies pagination, schema validation, and review of
the dependency changes. The lightweight preflight uses GitHub CLI and jq to
confirm availability before running that action. [uv sync](https://docs.astral.sh/uv/concepts/projects/sync/#partial-installations) ·
[Git diff](https://git-scm.com/docs/git-diff) ·
[CodeQL init inputs](https://github.com/github/codeql-action/blob/v4.39.3/init/action.yml) ·
[CodeQL cache implementation](https://github.com/github/codeql-action/blob/915412ff23e8b7659517e607487dbeae018f2934/src/trap-caching.ts) ·
[GitHub comparison API](https://docs.github.com/en/rest/dependency-graph/dependency-review) ·
[GitHub action references](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsuses) ·
[actionlint self-repository support](https://github.com/rhysd/actionlint/issues/711)

The [Router investigation](https://github.com/link-assistant/router/pull/853)
relates to the audit, classifier, and CodeQL issues. The
[Browser Commander investigation](https://github.com/link-foundation/browser-commander/pull/199)
reproduces the graph policy problem. The upstream dependency-review tracker
documents [403 responses with the setting enabled and disabled](https://github.com/actions/dependency-review-action/issues/164).

## Reproduction

Run the following tests with Python 3.15.2 and the locked dev dependencies.
To reproduce the earlier behavior, copy these updated test files into a
disposable checkout of `d29dfc08` with its workflow and script files intact.

```sh
python -m pytest tests/test_audit_dependencies.py tests/test_detect_code_changes.py \
  tests/test_check_dependency_graph.py tests/test_issue_183_workflows.py
```

The baseline had 37 failures and 200 passes. The failing tests identified the
ignored bootstrap flag, classifier false negatives, enabled caching for a
repeated default-branch push, the reported upload reference, and false
successful dependency graph probes.

## Inherited Actions failures

The [default-branch artifact round trip](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/actions/runs/46993768496/job/143867491761) logged successful finalization of artifact `15667225944`, then failed to find that ID roughly 0.3 seconds later. The same service behavior has been reported for named, pattern, and ID lookups. The shared action now allows its existing three attempts for temporary misses during discovery and download. A separate readiness check can pass before the download lookup fails, and switching to the REST endpoint introduces new permissions and can still fail when fetching the ZIP. [Upstream artifact report](https://github.com/actions/download-artifact/issues/505) · [Upstream retry proposal](https://github.com/actions/download-artifact/pull/506)

Run `node --throw-deprecation --test tests/artifact.test.mjs tests/deploy-pages.test.mjs` after installing the artifact action's locked npm dependencies. The added cases cover a delayed exact-name match, a delayed pattern match, a temporarily unavailable known ID, permanent absence, and immediate access refusal. The existing transport tests cover digest verification, archive extraction, and upload refusal.

The [default-branch release preflight](https://github.com/link-foundation/python-ai-driven-development-pipeline-template/actions/runs/46993768755/job/143867491381) also reported PyPI `422 invalid-publisher`. Its error lists the trusted publisher configuration required from a PyPI maintainer. On PRs, the existing report mode warns on credential refusal while allowing validation to proceed.
