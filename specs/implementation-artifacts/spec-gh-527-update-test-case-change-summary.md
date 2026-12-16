---
title: 'GH-527 Report all changed test case fields in update summary'
type: 'bugfix'
created: '2026-12-16'
status: 'in-review'
context: ['{project-root}/specs/project-context.md']
baseline_commit: 'bdce32733f4f8fa626e3f1e79104a71789c92ae4'
specLoopIteration: 2
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `update_test_case` persists a changed precondition but leaves it out of `changes` and `summary`. The summary also uses inconsistent rules across fields, so callers may mistake a successful update for a no-op.

**Approach:** Build the confirmation summary from a centralized description of the fields and operations that actually changed. Cover every writable update parameter in focused unit tests so future fields cannot silently be omitted.

## Boundaries & Constraints

**Always:** Preserve the existing response shape and readable change labels where practical. Report a field only when its value changed; preserve the idempotent “No changes made” result when there are no changes. Include `precondition` when changed. Preserve existing validation, service, and API error propagation; never turn a failed update into a success summary or swallow its error. Enforce PRD NFR11 with end-to-end verification against the sandbox TestOps instance or project.

**Ask First:** Any change to the update API, confirmation behavior, or output schema.

**Never:** Change what the service writes, modify generated client code, or edit the existing tool schema artifact as part of this issue.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Changed precondition | New precondition differs from current case | `changes` and `summary` report the precondition update | N/A |
| Other changed writable fields | A writable field or issue operation changes | Summary contains the corresponding change entry | N/A |
| Idempotent update | Supplied values equal current values, or no change is requested | No false change entries; summary says “No changes made (idempotent)” | N/A |
| Invalid update | Supplied data fails existing service validation | No success summary is returned | Preserve the existing validation exception and global error-hint handling |
| TestOps update failure | Fetch, patch, issue operation, or post-update readback raises | No success summary is returned | Propagate the existing service/API error unchanged for the global handler; do not catch or suppress it |
| Sandbox unavailable | E2E credentials or sandbox project are unavailable | NFR11 verification is reported as blocked, not passed | Record the missing sandbox prerequisite and leave NFR11 unverified |

</frozen-after-approval>

## Code Map

- `src/tools/update_test_case.py` -- constructs `TestCaseUpdate` and formats the tool response summary.
- `src/services/test_case_service.py` -- defines writable update fields and applies idempotent field comparisons; use actual before/after update state when reporting fields absent or differently represented on the case DTO.
- `tests/unit/test_tool_wrapper_coverage.py` -- existing focused unit coverage for update summary categories.
- `tests/unit/test_test_case_update_summary.py` -- service-level before/after coverage for writable fields, no-ops, issue operations, and errors.
- `tests/e2e/test_tool_outputs.py` -- live tool-output E2E coverage against the sandbox TestOps instance.

## Tasks & Acceptance

**Execution:**
- [x] `src/services/test_case_service.py` and `src/tools/update_test_case.py` -- centralize changed-field reporting using actual before/after values for scenario, custom-field, and issue updates -- avoid treating requested operations as proof of changes.
- [x] `tests/unit/test_tool_wrapper_coverage.py` and `tests/unit/test_test_case_update_summary.py` -- cover writable scalar fields, scenario/custom-field changes and no-ops, issue changes and no-ops, and service error propagation -- prevent omissions and false positive summaries.
- [x] `tests/e2e/test_tool_outputs.py` -- verify the live tool summary reports a changed precondition and the value persists in TestOps -- satisfy PRD NFR11 for the changed behavior.

**Acceptance Criteria:**
- Given a changed precondition, when `update_test_case` completes, then both `changes` and `summary` identify that the precondition was updated.
- Given any writable field or issue operation changes, when its update completes, then the response includes the corresponding change entry.
- Given a supplied value equal to the existing value, when the update completes, then it is not reported as changed.
- Given no effective changes, when the update completes, then the existing idempotent summary is returned.
- Given validation or TestOps reports an update error, when the tool executes, then the existing error is propagated and no success summary is returned.
- Given the sandbox TestOps instance or project is available, when the focused update-tool E2E test runs, then it verifies both the returned precondition summary and persisted precondition; completion waits for this verification unless sandbox access is explicitly blocked.

## Spec Change Log

- **Finding:** Review showed `TestCaseDtoWithCF` omits `steps` and `attachments` and represents `custom_fields` as DTOs, so comparing request values to those attributes labels idempotent updates as changed; issue summaries also reflected requested operations without checking their effect. **Amendment:** Require actual before/after state for scenario, custom-field, and issue summaries and test those realistic model shapes. **Known-bad state avoided:** treating a requested operation or a mismatched model representation as proof that persisted state changed. **KEEP:** Preserve scalar declarative summary mapping, per-parameter coverage, idempotent no-op output, propagated errors, and NFR11 sandbox verification of tool summary plus persisted precondition.

## Design Notes

`TestCaseDtoWithCF` does not expose scenario steps or attachments and represents custom fields as DTOs, so the tool must not compare those request values directly to case DTO attributes. Summary generation should use the service's actual changed-field result or equivalent before/after normalized state. Issue additions, removals, and clearing should be listed only when the linked issue set actually changes. Keep this comparison in the service layer where update behavior and normalization are available; the tool should only format the resulting change descriptions.

## Verification

**Commands:**
- `uv run pytest tests/unit/test_tool_wrapper_coverage.py tests/unit/test_test_case_update_summary.py -q` -- expected: focused summary tests pass.
- `uv run ruff check src/services/test_case_service.py src/tools/update_test_case.py tests/unit/test_tool_wrapper_coverage.py tests/unit/test_test_case_update_summary.py tests/e2e/test_tool_outputs.py` -- expected: no lint errors.
- `uv run mypy --strict src/services/test_case_service.py src/tools/update_test_case.py` -- expected: no type errors.
- `uv run --env-file .env.test pytest tests/e2e/test_tool_outputs.py -k update_tool -q` -- expected: sandbox readback confirms the precondition summary and persisted value, satisfying PRD NFR11; if unavailable, record the upstream blocker.

Source: `specs/prd.md#NFR11` requires end-to-end tests that verify tool execution results in a sandbox TestOps instance or project.

**Results:** `uv run pytest tests/unit/test_tool_wrapper_coverage.py tests/unit/test_test_case_update_summary.py -q` passed (25 tests). Ruff passed for the service, tool, and touched test files. `uv run mypy --strict src/services/test_case_service.py src/tools/update_test_case.py` passed. `uv run --env-file .env.test pytest tests/e2e/test_tool_outputs.py -k update_tool -q` passed (3 tests), including sandbox summary and persisted-value readback, satisfying NFR11.
