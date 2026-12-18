---
title: 'Story 13.1: Bulk read of full test case details'
type: 'feature'
created: '2026-12-18'
status: 'ready-for-dev'
baseline_commit: '875866a'
github_issue: 514
context:
  - 'https://github.com/ivanostanin/lucius-mcp/issues/514'
  - '../project-planning-artifacts/epics.md'
  - '../../docs/architecture.md'
  - '../../docs/development.md'
  - '../../specs/project-context.md'
  - '../../src/services/search_service.py'
  - '../../src/services/test_case_service.py'
  - '../../src/client/client.py'
  - '../../src/tools/search.py'
  - '../../src/tools/output_schemas.py'
  - '../../src/tools/annotations.py'
  - '../../src/utils/links.py'
  - '../../openapi/allure-testops-service/filtered-report-service.json'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** No tool reads the full content of many test cases at once. Comparing a set of cases with an external source (e.g. "which of these 100 cases differ from the plan?") currently requires: `list_test_cases`/`search_test_cases` for IDs, then one `get_test_case_details` per case for description, precondition, steps, and custom fields (and `expected_result`, once exposed). Through MCP that's N tool calls, each full result lands in the agent's context — slow and costly for a few hundred cases. The usual workaround is to drop the MCP server and loop over the REST API in a script. Live-verified on lucius-mcp 0.17.9: the live tool list has no bulk or projected test-case read.

**Approach:** Add a bulk-read tool that fetches many test cases concurrently with a bounded semaphore (same pattern as `add_results`/`upload_test_results`), returns compact JSON with per-item errors instead of failing the whole batch, and accepts a `fields` projection so callers can ask only for what they compare (`["name", "tags", "precondition", "expected_result", "steps", "custom_fields"]`). This is the prerequisite for the sync/upsert and diff features (separate issues 515/516). One of the solution variants from the issue — the `test_case_ids` + paging + projection variant — is sufficient; the `aql`/tag filter paging variant is deferred to a follow-up unless the maintainer requests both.

## Boundaries & Constraints

**Always:** Follow the thin-tool / fat-service pattern (`src/tools/` thin wrappers, `src/services/` holds all business logic; `src/client/` is the generated + hand-written client, never hand-edited generated code). Use `async`/`httpx`-only I/O and `asyncio.Semaphore` for bounded concurrency (mirror `LaunchService.add_results` in `src/services/launch_service.py:949` — validate inputs before any upstream call, then gather with `return_exceptions=True` and classify per-item failures vs successes). Return compact JSON with per-item errors (same shape as `upload_test_results` reports failures) — never fail the whole batch on one bad ID. Support `fields`/`depth` projection so payload size stays bounded. Keep `project_id`, `output_format`, and URL enrichment consistent with `get_test_case_details`/`list_test_cases` (use `src/utils/links.py` helpers when emitting URLs). Publish a concrete `output_fields` schema (`src/tools/output_schemas.py`) and keep plain/JSON output parity. Telemetry flows through existing `TelemetryService` tool-usage events — do not add a new telemetry surface. Errors surface as actionable agent hints through the global handler, never as silent failures.

**Ask First:** Whether to also accept an `aql`/tag filter plus paging as the input selector (issue lists it as an alternative to `test_case_ids`). The default for this story is the `test_case_ids: list[int]` variant only; add the AQL-filter path only if the maintainer confirms it belongs in the same story.

**Never:** Do not hand-edit `src/client/generated/` or change `scripts/filter_openapi.py` / regenerate the client unless the story explicitly requires it — if a generated operation is missing, surface it as a design note and propose the minimal OpenAPI filter change in a follow-up. Do not invent a bulk upstream endpoint that doesn't exist in the checked-in filtered spec — the bulk is a client-side concurrent fetch over the existing `GET /api/testcase/{id}` path (via `AllureClient.get_test_case` / `SearchService.get_test_case_details`), bounded by a semaphore. Do not add destructive-operation gating (this is a read-only tool). Do not dump raw generated DTOs or dictionaries as public output — project through the curated application-owned rows used by `get_test_case_details`. Do not change `get_test_case_details`, `list_test_cases`, or `search_test_cases` behavior or schemas. Do not leak tokens or raw API bodies in errors.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path (IDs) | `test_case_ids: [1,2,3]`, valid `fields`/`depth` | Concurrent reads (semaphore-bounded), compact rows for each ID; invalid IDs appear as per-item errors, not batch failure | Classify `NotFound` vs transient `AllureAPIError` per item |
| Cap | `test_case_ids` longer than the cap (e.g. 100) | Local validation error before any upstream call | `AllureValidationError` with hint; no upstream calls made |
| Empty / bad IDs | Empty list, non-ints, negatives, duplicates | Local validation error (empty/non-positive) or deduplication then fetch | Validation hint identifying the offending input |
| Missing case | One ID not found | That entry is a per-item error (`not_found`), other items still returned | Batch not failed; error carries the ID and upstream hint |
| Transient failure | One fetch times out / 5xx | That entry is a per-item error (`unavailable`), marked retryable in the hint | Other items still returned |
| Projection | `fields: ["name","tags","steps"]` with `depth` | Only requested top-level fields are populated; unrequested fields are omitted (not `null`); `depth` only applies when `steps` is requested | Unknown field name → local validation error |
| Output parity | `output_format` plain vs JSON | Equivalent structured data; plain renders a compact per-case summary | N/A |
| Auth/project | Missing token or `project_id` | Same validation as `get_test_case_details` | `AuthenticationError` / `AllureValidationError` before fetch |

</frozen-after-approval>

## Code Map

- `src/services/search_service.py` — add the bulk method (e.g. `get_test_cases_details` / `get_bulk_test_case_details`) — validates `test_case_ids`/`fields`/`depth`, deduplicates IDs, creates a bounded `asyncio.Semaphore`, fans out to the existing single-case read path (`get_test_case_details` or the underlying `AllureClient.get_test_case` + scenario/attachments assembly), gathers with `return_exceptions=True`, and returns a structured result with successes and per-item errors. Reuse the existing `TestCaseDetails` dataclass and `steps_source` semantics. Keep pagination of attachments (if projected) consistent with `SearchService._list_test_case_attachments`.
- `src/services/test_case_service.py` — only if any of the projected fields (e.g. `custom_fields` with values) are more faithfully assembled there; otherwise the search service can remain the sole owner (mirror `get_test_case_details` ownership in `src/tools/search.py` vs `src/tools/create_test_case.py`).
- `src/tools/search.py` — add the bulk tool (e.g. `get_test_cases_details`) as a thin wrapper: validate IDs, delegate to the service, resolve `base_url`/`project_id` from the client, build plain and JSON payloads via the same helpers used by `get_test_case_details`, and return `render_output(...)`. Decorate with `@output_fields(..., model=...)`. Do not add `try/except` — let service exceptions reach the global handler.
- `src/tools/__init__.py` — import the new tool and add it to `__all__`; registration is automatic via `all_tools`.
- `src/tools/annotations.py` — add the tool's read-only/destructive/idempotent flags and tag set (read-only, not destructive, tags: `{"test-case"}` or `{"test-case","search"}` — match `get_test_case_details`).
- `src/tools/output_schemas.py` — publish the concrete output schema: a bulk envelope with `total`, `succeeded`, `failed`, `items` (curated detail rows with projection applied), `errors` (per-item `BulkItemError` with `test_case_id`, `code`, `message`), and preserve `url` enrichment. Keep the per-item row shape consistent with `TestCaseDetailsOutput` so diff/upsert stories can reuse it. Add `output_fields` coverage that mirrors `TestCaseDetailsOutput`.
- `src/utils/links.py` — reuse `test_case_url` for each returned row; no new link helper is expected.
- `docs/tools.md` — add the tool row to the Test Case / Search table with parameters, projection semantics, cap, and the per-item-error contract.
- `openapi/` / `src/client/generated/` / `scripts/filter_openapi.py` — out of scope unless a missing operation forces a minimal filter change; document as a design note if encountered.
- Tests — see Tasks & Acceptance. Keep all existing test-case/search tests green.

## Tasks & Acceptance

**Execution:**
- [ ] `src/services/search_service.py` — add the bulk method with local validation (cap e.g. 100, positive ints, deduplication), bounded `asyncio.Semaphore` concurrent fan-out over the existing single-case read path, `asyncio.gather(..., return_exceptions=True)`, per-item success/error classification (not-found vs transient vs validation), `fields` projection (omit unrequested keys, don't emit them as `null`), and `depth` for steps (reuse `_serialize_step`/`_depth_reached`/`_next_depth` semantics from `src/tools/search.py` or extract a shared helper rather than duplicating). Return a structured result object the tool can render. — (AC: #1, #2, #3, #4, #6)
- [ ] `src/tools/search.py` — add the bulk tool as a thin wrapper with `@output_fields(..., model=BulkTestCasesOutput)` (or equivalent), `project_id`/`output_format` parity with `get_test_case_details`, plain/JSON parity (plain = compact per-case summary, JSON = structured envelope with `items` + `errors`), and no `try/except`. — (AC: #1, #3, #4, #5)
- [ ] `src/tools/__init__.py` + `src/tools/annotations.py` + `src/tools/output_schemas.py` — register the tool, publish its output schema and annotation flags, and add output-schema coverage mirroring `TestCaseDetailsOutput`. — (AC: #5)
- [ ] `docs/tools.md` — document the tool, its `test_case_ids` cap, `fields`/`depth` projection, and the per-item-error contract. — (AC: #5)
- [ ] Tests — service-level: cap/empty/bad-ID validation, deduplication, not-found vs transient per-item errors, projection omits unrequested keys, depth applies only to steps. Tool-level: plain/JSON parity, payload fields and URL construction, cap enforcement before upstream calls, per-item errors don't fail the batch. Regression: existing `get_test_case_details`/`list_test_cases`/`search_test_cases` suites remain green. — (AC: #6)
- [ ] Optional (ask first): add the `aql`/tag-filter + paging selector as an alternative input path if the maintainer confirms it belongs in the same story; otherwise leave it for a follow-up.

**Acceptance Criteria:**
1. Given a list of test case IDs (capped, e.g. 100), when the bulk tool is called, then it fetches cases concurrently with a bounded semaphore (mirroring `add_results`) and returns compact JSON rows for the requested IDs.
2. Given `fields` (and `depth` for steps), when projection is requested, then only those fields are populated and unrequested fields are omitted (not emitted as `null`/`[]`), and payload size is bounded accordingly.
3. Given one or more IDs are missing or transiently fail, when the batch is fetched, then only those entries appear as per-item errors and the rest of the batch still succeeds — the same contract as `upload_test_results`.
4. Given `test_case_ids` exceeds the cap or contains bad values (empty, non-ints, negatives), the tool rejects locally with an actionable validation error before any upstream call.
5. Given MCP/CLI/docs inspection, the tool publishes a concrete output schema, has correct read-only annotations, appears in `docs/tools.md`, and has plain/JSON parity with `get_test_case_details`-equivalent row shapes.
6. Given the automated suite, focused service + tool tests pass and existing test-case/search tools remain unchanged (no behavior or schema drift).

## Spec Change Log

- 2026-12-18: Story created from GH issue #514 (bulk read of full test case details). Baseline `875866a`.

## Design Notes

- **Upstream contract:** There is no generated bulk-read operation in the checked-in filtered spec for test cases. The implementation bulk is a client-side concurrent fetch over the existing `GET /api/testcase/{id}` path (via `AllureClient.get_test_case` + `get_test_case_scenario` + attachment listing assembled by `SearchService.get_test_case_details`). Do not invent a bulk endpoint; if a server-side bulk is later added to TestOps, it can replace the fan-out without changing the tool's public contract.
- **Reuse `get_test_case_details`:** The bulk method should reuse the existing single-case assembly (including the `steps_source: "scenario" | "last_result"` fallback for auto-test-imported cases via `SearchService._get_scenario_from_last_result` and the deduplicated attachment collection via `SearchService._list_test_case_attachments`) rather than reimplementing it per item. This keeps scenario/last-result/attachment semantics identical between single and bulk reads.
- **Concurrency shape:** Mirror `LaunchService.add_results` (`src/services/launch_service.py:949`) — validate/normalize every item before any remote call, create `semaphore = asyncio.Semaphore(MAX_CONCURRENT_...)`, define `create_one`/`fetch_one` that holds the semaphore, `await asyncio.gather(*..., return_exceptions=True)`, then classify `BaseException` per item (re-raise `CancelledError`, map `NotFound` → `not_found`, other `AllureAPIError` → `unavailable` with retryable hint). Choose a conservative concurrency (e.g. 5–10) and cap the batch (e.g. 100) — validate the cap locally before any upstream call.
- **Per-item error model:** Mirror `upload_test_results` / `LaunchResultUploadResult` — the envelope carries `succeeded` rows and `failed` entries with `index`/`test_case_id`, `code`, and `message`. Do not reuse HTTP status codes as the public error code; use stable `code` values (`not_found`, `unavailable`, `validation_error`).
- **Projection:** `fields` is an allowlist over the `TestCaseDetailsOutput` keys (e.g. `id`, `name`, `status`, `description`, `precondition`, `expected_result`, `automated`, `test_layer`, `workflow`, `links`, `issues`, `tags`, `custom_fields`, `attachments`, `steps`, `steps_source`, `url`). When `steps` is not in `fields`, `depth` is ignored (do not fetch scenarios). Validate unknown field names locally with an actionable error listing the allowed set. `id` is always included even if not listed (it's the correlation key for per-item errors).
- **Plain vs JSON parity:** Plain is a compact per-case summary (mirroring `_format_test_case_details` but one block per case, truncated when projection is narrow); JSON is the structured envelope with `items` + `errors`. Both must expose equivalent data and the same `url` enrichment via `test_case_url`.
- **Downstream stories:** GH-515 (upsert) and GH-516 (diff) depend on this story. Keep the per-item row shape stable and identical to `TestCaseDetailsOutput` so those stories can reuse it without re-parsing. GH-512's `expected_result` (empty string vs `null` vs missing) semantics must be preserved in the bulk rows.
- **Do not expand scope:** Tag/AQL-filter paging as a selector, `expected_result` exposure (GH-512), and custom-field pagination (GH-521/522) are separate concerns — don't fix them here. If `fields` includes `custom_fields`, return whatever `get_test_case_details` currently returns for that case.

## Verification

**Commands:**
- `uv run pytest tests/unit/test_search_service.py tests/integration/test_search_tools.py -q` — expected: focused search/bulk suites pass, no regressions on existing test-case/search tools.
- `uv run pytest tests/unit/test_output_schemas.py -q` — expected: output-schema suite passes including the new bulk output schema.
- `uv run ruff format --check . && uv run rfp check .` — expected: clean (run `ruff format .` to fix).
- `uv run mypy --strict src` — expected: type checking succeeds.

## Open Questions

- Should the bulk tool also accept an `aql`/tag-filter plus paging as the input selector (issue lists it as an alternative to `test_case_ids`)?
  - Default for this story: `test_case_ids` only; add the AQL-filter path only if Ivan confirms it belongs in the same story — otherwise it goes in a follow-up.
- What cap and concurrency values should be the default? Issue suggests 100 IDs as a cap; `add_results` uses `MAX_LAUNCH_RESULT_UPLOAD_BATCH_SIZE` / `MAX_LAUNCH_RESULT_UPLOAD_CONCURRENCY` — should the bulk read reuse the same constants or get its own `MAX_BULK_TEST_CASE_DETAILS_*` pair?
- Should `fields` default to a minimal set or to the full `TestCaseDetailsOutput` when omitted? The issue's projection example is the minimal set the caller needs for diffing; defaulting to full is simpler for ad-hoc use but costs more payload.
- Is CLI coverage (`lucius search get-bulk` or similar) expected in this story, or should this stay MCP-only until the sync/diff stories define the CLI surface?

## Dev Agent Record

### Agent Model Used

—

### Debug Log References

—

### Completion Notes List

—

### File List

—
