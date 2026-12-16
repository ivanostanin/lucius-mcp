---
title: 'Issue #513: Preserve upload test result fields'
type: 'bugfix'
created: '2026-12-16'
status: 'done'
context: []
baseline_commit: '424d3162a216933b45a1b0a708f63ca69839daa6'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `upload_test_results` silently drops result tags and links, always creates manual results, and ignores other unrecognized keys. Callers cannot reliably record automated results and may believe metadata was saved when it was not.

**Approach:** Preserve supported result metadata through validation and TestOps DTO creation. Honor an optional boolean `manual` while retaining `true` as the default, and reject unsupported top-level result keys before any results are created.

## Boundaries & Constraints

**Always:** Accept `tags` as a list of strings and `links` as a list of objects with required `name` and `url` plus optional `type`; reuse existing link normalization. Validate all result objects before remote creation. Keep current behavior when `manual` is omitted. Enforce PRD NFR11 with end-to-end verification against the sandbox TestOps instance or project.

**Ask First:** None.

**Never:** Do not change launch archive uploads or manual-result resolution workflows. Do not silently discard unknown result keys or change the default manual behavior.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Default manual mode | Result omits `manual` | Created result has `manual=True` | N/A |
| Automated result | Result has `manual=False` | Created result has `manual=False` | N/A |
| Metadata mapping | Valid tags and links supplied | Tag and link DTOs retain the supplied values | N/A |
| Invalid field | Unknown key, non-boolean `manual`, or malformed tags/links | Batch is rejected during preflight; no result is created | Identify the result index and field |

</frozen-after-approval>

## Code Map

- `src/services/launch_service.py` -- validates upload result dictionaries, builds upload DTOs, and creates launch-linked TestOps results.
- `src/utils/links.py` -- existing link normalization helper.
- `src/tools/launches.py` -- public `upload_test_results` result-field description.
- `tests/unit/test_launch_service.py` -- service DTO mapping and validation coverage.

## Tasks & Acceptance

**Execution:**
- [x] `src/services/launch_service.py` -- validate supported keys and field shapes, map links through the upload DTO and tags/links/manual into the result creation DTO -- preserve metadata and prevent silent data loss.
- [x] `src/tools/launches.py` -- document tags, links, and optional manual in the tool schema and docstring -- make supported inputs discoverable.
- [x] `tests/unit/test_launch_service.py` -- cover tags/links/manual mapping, default manual behavior, and rejection of unknown or malformed fields -- guard the upload contract.
- [x] `tests/e2e/test_launch_manual_execution.py` -- add sandbox readback coverage for `add_results`, tags, links, and `manual=False` -- satisfy NFR11 for the behavior changed here.

**Acceptance Criteria:**
- Given valid result tags and links, when `upload_test_results` creates the result, then TestOps receives those values.
- Given `manual=False`, when a result is created, then the created DTO carries `manual=False`; when omitted, it carries `manual=True`.
- Given any unsupported result key, when a batch is submitted, then validation fails before remote result creation and identifies the offending result field.
- Given the sandbox TestOps instance or project is available, when the focused launch E2E coverage runs, then it verifies that created result fields persist in TestOps; story completion waits for this verification unless upstream sandbox capability makes it explicitly blocked.

## Spec Change Log

## Design Notes

The generated `UploadTestResultDto` supports links but has no `tags` or `manual` fields. The created-result path uses `TestResultCreateV2Dto`, which supports all three requested fields; keep validation and creation mappings aligned without editing generated models.

## Verification

**Commands:**
- `uv run pytest tests/unit/test_launch_service.py` -- expected: focused launch-service tests pass.
- `uv run --env-file .env.test pytest tests/e2e/test_launch_manual_execution.py -q` -- expected: sandbox TestOps readback confirms tags, links, and automated/manual result behavior; if unavailable, record the upstream blocker.

**Results:** `uv run pytest tests/unit/test_launch_service.py -q` passed (149 tests); Ruff and `mypy --strict src` passed. The sandbox E2E command passed all four tests, including readback of tags, link name/URL/type, and `manual=False`, satisfying NFR11.

## Suggested Review Order

**Upload flow and validation**

- Start with batch preflight and result creation flow.
  [`launch_service.py:943`](../../src/services/launch_service.py#L943)

- Check field normalization and strict unknown-key rejection.
  [`launch_service.py:2558`](../../src/services/launch_service.py#L2558)

- Review metadata validation and created-result DTO mapping.
  [`launch_service.py:1802`](../../src/services/launch_service.py#L1802)

**Public tool contract**

- Confirm the supported result fields and defaults are described.
  [`launches.py:191`](../../src/tools/launches.py#L191)

**Verification coverage**

- Review mapping, defaults, malformed fields, and preflight tests.
  [`test_launch_service.py:1021`](../../tests/unit/test_launch_service.py#L1021)

- Review sandbox readback for persisted metadata and automated mode.
  [`test_launch_manual_execution.py:65`](../../tests/e2e/test_launch_manual_execution.py#L65)
