---
title: 'Run Ruff for external pull requests'
type: 'bugfix'
baseline_commit: 9739bc851533b9de7aaf3aa1a030b9b99f6beed8
created: '2026-12-16'
status: 'done'
context:
  - '{project-root}/docs/development.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The PR quality workflow supplies `vars.PYTHON_VERSION` to its reusable Python check. PR 530 comes from the `Beehtrix/lucius-mcp` fork, so GitHub did not expose the base repository's Actions variable to this fork-triggered run; the expression resolved to an empty string. The workflow then invoked `uv run --python  ruff check .`, so uv treated `ruff` as the requested interpreter and exited before linting.

**Approach:** Give the PR quality job a supported Python version fallback while preserving the configured version when available. Keep Ruff enabled for external pull requests so the fallback allows the lint step to run.

## Boundaries & Constraints

**Always:** Preserve the existing repository variable override and the quality job's Ruff check. Use Python 3.14 as the fallback, matching the reusable workflow default and current project baseline.

**Ask First:** Any change to the Python version matrix, Ruff scope, or permissions.

**Never:** Skip or weaken linting for fork PRs, require secrets for Ruff, or change unrelated PR jobs.

</frozen-after-approval>

## Code Map

- `.github/workflows/pr-quality-gate.yml` -- passes the repository's configured Python version to the reusable quality workflow.
- `.github/workflows/_python_check.yml` -- installs Python and runs Ruff when `run-lint` is enabled; its input default is 3.14.

## Tasks & Acceptance

**Execution:**
- [x] `.github/workflows/pr-quality-gate.yml` -- provide `vars.PYTHON_VERSION` with a `3.14` fallback -- ensure external PRs reach setup and Ruff when the repository variable is unavailable.
- [x] `.github/workflows/pr-quality-gate.yml` -- retain the normal lint-enabled call -- ensure the fallback does not bypass Ruff.

**Acceptance Criteria:**
- Given an external pull request where `vars.PYTHON_VERSION` is empty, when the Python quality job runs, then it uses Python 3.14 and executes Ruff without passing an empty `--python` argument.
- Given a pull request where `vars.PYTHON_VERSION` is configured, when the Python quality job runs, then it continues to use that configured version and runs Ruff.
- Given portable runtime matrix jobs, when they run, then their configured matrix versions and lint settings remain unchanged.

## Spec Change Log

## Verification

**Commands:**
- Not run; the change only alters a GitHub Actions workflow input and does not change Python code.
- Inspect the workflow diff to confirm the fallback expression preserves a configured version and Ruff remains enabled.

## Suggested Review Order

- The caller resolves the fork-safe Python version before entering the shared quality workflow.
  [`pr-quality-gate.yml:21`](../../.github/workflows/pr-quality-gate.yml#L21)
