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

**Approach:** Add a bulk-read tool that fetches many test cases concurrently with a bounded semaphore (same pattern as `add_results`/`upload_test_results`), returns compact JSON with per-item errors instead of failing the whole batch, and accepts a `fields` projection so callers can ask only for what they compare (`["name", "tags", "precondition", "expected_result", "steps", "custom_fields"]`). This is the prerequisite for the sync/upsert and diff features (separate issues 515/516). Both solution variants from the issue are in scope: `test_case_ids: list[int]` (capped, e.g. 100) with direct detail fetch, **and** an `aql`/tag-filter plus paging selector that resolves IDs via the existing `search_test_cases`/`list_test_cases` path and then fetches details for the resolved page.

## Boundaries & Constraints

**Always:** Follow the thin-tool / fat-service pattern (`src/tools/` thin wrappers, `src/services/` holds all business logic; `src/client/` is the generated + hand-written client, never hand-edited generated code). Use `async`/`httpx`-only I/O and `asyncio.Semaphore` for bounded concurrency (mirror `LaunchService.add_results` in `src/services/launch_service.py:949` — validate inputs before any upstream call, then gather with `return_exceptions=True` and classify per-item failures vs successes). Return compact JSON with per-item errors (same shape as `upload_test_results` reports failures) — never fail the whole batch on one bad ID. Support `fields`/`depth` projection so payload size stays bounded. Keep `project_id`, `output_format`, and URL enrichment consistent with `get_test_case_details`/`list_test_cases` (use `src/utils/links.py` helpers when emitting URLs). Publish a concrete `output_fields` schema (`src/tools/output_schemas.py`) and keep plain/JSON output parity. Telemetry flows through existing `TelemetryService` tool-usage events — do not add a new telemetry surface. Errors surface as actionable agent hints through the global handler, never as silent failures. Per NFR11, add sandbox E2E coverage that verifies tool execution results against a real TestOps instance/project (see Verification). Add CLI coverage for the new route(s) per NFR12–NFR15 (route matrix, CLI-only rendering, `uv run lucius` E2E).

**AQL selector:** Accept both `test_case_ids: list[int]` (capped, e.g. 100) and an `aql`-filter plus paging selector (`aql`/`query` + `page`/`size`) that resolves matching IDs via the existing search path and then bulk-fetches details for that page. Exactly one selector must be supplied; supplying neither or both is a local validation error. Paging semantics match `search_test_cases` (`page` zero-based, `size` max 100). The AQL path reuses existing AQL validation (`AllureValidationError` with schema hint) and does not reimplement query parsing.

**Never:** Do not hand-edit `src/client/generated/` or change `scripts/filter_openapi.py` / regenerate the client unless the story explicitly requires it — if a generated operation is missing, surface it as a design note and propose the minimal OpenAPI filter change in a follow-up. Do not invent a bulk upstream endpoint that doesn't exist in the checked-in filtered spec — the bulk is a client-side concurrent fetch over the existing `GET /api/testcase/{id}` path (via `AllureClient.get_test_case` / `SearchService.get_test_case_details`), bounded by a semaphore. Do not add destructive-operation gating (this is a read-only tool). Do not dump raw generated DTOs or dictionaries as public output — project through the curated application-owned rows used by `get_test_case_details`. Do not change `get_test_case_details`, `list_test_cases`, or `search_test_cases` behavior or schemas. Do not leak tokens or raw API bodies in errors.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path (IDs) | `test_case_ids: [1,2,3]`, valid `fields`/`depth` | Concurrent reads (semaphore-bounded), compact rows for each ID; invalid IDs appear as per-item errors, not batch failure | Classify `NotFound` vs transient `AllureAPIError` per item |
| Happy path (AQL) | `aql: 'tag="smoke"'`, `page`/`size`, valid `fields`/`depth` | Resolve matching IDs via search path, then concurrent detail fetch for that page; return envelope with pagination + items/errors | Invalid AQL → `AllureValidationError` with schema hint before fetch |
| Selector validation | Neither selector, or both supplied | Local validation error before any upstream call | `AllureValidationError` hinting exactly-one-selector rule |
| Cap | `test_case_ids` or resolved page larger than `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE` (100) | Local validation error before any upstream call | `AllureValidationError` with hint; no upstream calls made |
| Empty / bad IDs | Empty list, non-ints, negatives, duplicates | Local validation error (empty/non-positive) or deduplication then fetch | Validation hint identifying the offending input |
| Missing case | One ID not found | That entry is a per-item error (`not_found`), other items still returned | Batch not failed; error carries the ID and upstream hint |
| Transient failure | One fetch times out / 5xx | That entry is a per-item error (`unavailable`), marked retryable in the hint | Other items still returned |
| Projection (explicit) | `fields: ["name","tags","steps"]` with `depth` | Only requested top-level fields are populated; unrequested fields are omitted (not `null`); `depth` only applies when `steps` is requested | Unknown field name → local validation error |
| Projection (default) | `fields` omitted | Minimal diff set (`name`, `tags`, `precondition`, `expected_result`, `steps`, `custom_fields`) is returned | N/A |
| Output parity | `output_format` plain vs JSON | Equivalent structured data; plain renders a compact per-case summary | N/A |
| Auth/project | Missing token or `project_id` | Same validation as `get_test_case_details` | `AuthenticationError` / `AllureValidationError` before fetch |

</frozen-after-approval>

## Code Map

- `src/services/search_service.py` — add the bulk method (e.g. `get_test_cases_details` / `get_bulk_test_case_details`) — validates exactly one of `test_case_ids` vs `aql`/`query`+`page`/`size` (hint on violation), deduplicates IDs, introduces `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE = 100` and `MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY` (e.g. 5–10) as dedicated constants (do not reuse `MAX_LAUNCH_RESULT_UPLOAD_*`), creates a bounded `asyncio.Semaphore`, resolves the AQL path to IDs via the existing `search_test_cases`/`list_test_cases` search path (reusing AQL validation), fans out to the existing single-case read path (`get_test_case_details` or the underlying `AllureClient.get_test_case` + scenario/attachments assembly), gathers with `return_exceptions=True`, and returns a structured result with successes and per-item errors. Defaults `fields` to the minimal diff set when omitted. Reuse the existing `TestCaseDetails` dataclass and `steps_source` semantics. Keep pagination of attachments (if projected) consistent with `SearchService._list_test_case_attachments`.
- `src/services/test_case_service.py` — only if any of the projected fields (e.g. `custom_fields` with values) are more faithfully assembled there; otherwise the search service can remain the sole owner (mirror `get_test_case_details` ownership in `src/tools/search.py` vs `src/tools/create_test_case.py`).
- `src/tools/search.py` — add the bulk tool (e.g. `get_test_cases_details`) as a thin wrapper accepting both `test_case_ids` and the `aql`/`query`+`page`/`size` selector (exactly one required): validate the selector rule, delegate to the service, resolve `base_url`/`project_id` from the client, build plain and JSON payloads via the same helpers used by `get_test_case_details`, and return `render_output(...)`. Decorate with `@output_fields(..., model=...)`. Do not add `try/except` — let service exceptions reach the global handler.
- `src/tools/__init__.py` + `src/cli/route_matrix.py` — import/register the new tool and add the canonical CLI route(s) (e.g. `test_case.get_many` or `test_case.bulk_get` — align with existing `test_case` entity naming) to `CANONICAL_ROUTE_MATRIX`; registration is automatic via `all_tools`. Regenerate shell completions (`deployment/scripts/generate_completions.py`) and update `src/cli/data/tool_schemas.json` / `docs/mcp_manifest.json` via the established generation workflow (do not hand-edit generated output).
- `src/tools/annotations.py` — add the tool's read-only/destructive/idempotent flags and tag set (read-only, not destructive, idempotent read, tags: `{"test-case"}` or `{"test-case","search"}` — match `get_test_case_details`).
- `src/tools/output_schemas.py` — publish the concrete output schema: a bulk envelope with `total`, `succeeded`, `failed`, `items` (curated detail rows with projection applied), `errors` (per-item `BulkItemError` with `test_case_id`, `code`, `message`), and preserve `url` enrichment. Keep the per-item row shape consistent with `TestCaseDetailsOutput` so diff/upsert stories can reuse it. Add `output_fields` coverage that mirrors `TestCaseDetailsOutput`.
- `src/utils/links.py` — reuse `test_case_url` for each returned row; no new link helper is expected.
- `docs/tools.md` + `README.md` (if it lists tools) — add the tool row to the Test Case / Search table with parameters, both selectors, projection semantics (including the minimal default), cap, and the per-item-error contract.
- `openapi/` / `src/client/generated/` / `scripts/filter_openapi.py` — out of scope unless a missing operation forces a minimal filter change; document as a design note if encountered.
- Tests — see Tasks & Acceptance. Keep all existing test-case/search tests green.

## Tasks & Acceptance

**Execution:**
- [ ] `src/services/search_service.py` — introduce `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE = 100` and `MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY` (dedicated constants, not reused from launch upload), add the bulk method with local validation (exactly one of `test_case_ids` vs `aql`/`query`+`page`/`size`, cap enforcement via the new constant, positive ints, deduplication, invalid AQL → `AllureValidationError` with hint), AQL selector that resolves matching IDs via the existing search path, bounded `asyncio.Semaphore` concurrent fan-out over the existing single-case read path, `asyncio.gather(..., return_exceptions=True)`, per-item success/error classification (not-found vs transient vs validation), `fields` projection defaulting to the minimal diff set when omitted (omit unrequested keys, don't emit them as `null`), and `depth` for steps (reuse `_serialize_step`/`_depth_reached`/`_next_depth` semantics from `src/tools/search.py` or extract a shared helper rather than duplicating). Return a structured result object the tool can render. — (AC: #1, #2, #3, #4, #6)
- [ ] `src/tools/search.py` — add the bulk tool as a thin wrapper accepting both `test_case_ids` and `aql`/`query`+`page`/`size` selectors (exactly one required) with `@output_fields(..., model=BulkTestCasesOutput)` (or equivalent), `project_id`/`output_format` parity with `get_test_case_details`, default `fields` → minimal diff set, plain/JSON parity (plain = compact per-case summary, JSON = structured envelope with `items` + `errors` + `pagination` for the AQL path), and no `try/except`. — (AC: #1, #2, #3, #4, #5)
- [ ] `src/tools/__init__.py` + `src/tools/annotations.py` + `src/tools/output_schemas.py` — register the tool, publish its output schema (envelope with `total`/`succeeded`/`failed`/`items`/`errors` plus AQL pagination when applicable) and annotation flags (read-only, tags), and add output-schema coverage mirroring `TestCaseDetailsOutput`. — (AC: #5)
- [ ] `docs/tools.md` — document the tool, both selectors (`test_case_ids` capped at 100 and `aql`/`query`+`page`/`size`), `fields` minimal default vs explicit full projection, `depth` for steps, the per-item-error contract, and the exactly-one-selector validation. — (AC: #5)
- [ ] Tests — service-level: exactly-one-selector validation, cap/empty/bad-ID/bad-AQL validation (AQL errors mirror `search_test_cases`), deduplication, not-found vs transient per-item errors, minimal default `fields` when omitted vs explicit projection that omits unrequested keys, depth applies only to steps, dedicated `MAX_BULK_TEST_CASE_DETAILS_*` constants are used. Tool-level: plain/JSON parity for both selectors, payload fields and URL construction, cap enforcement before upstream calls, per-item errors don't fail the batch. Regression: existing `get_test_case_details`/`list_test_cases`/`search_test_cases` suites remain green. — (AC: #6)
- [ ] CLI — add the canonical `entity/action` route(s) (e.g. `test_case get_many`/`bulk_get`) in `src/cli/route_matrix.py`, verify `uv run lucius test_case get_many --help` and representative `uv run lucius test_case get_many --args '{...}'` flows via the `uv run lucius` E2E harness (`tests/e2e/test_cli_entity_commands_uv_run.py` or a focused sibling), with mocked integration coverage for both selectors and plain/JSON rendering. Regenerate shell completions and verify NFR14 (100% canonical route coverage) still holds. — (AC: #5, #7)
- [ ] E2E (NFR11) — add `tests/e2e/test_bulk_test_case_details.py` (or extend the appropriate E2E suite) with sandbox-gated coverage: create a small set of real test cases (via `cleanup_tracker`), bulk-fetch them by IDs and via AQL, assert the minimal default vs explicit `fields` projection, per-item `not_found` for a bad ID, and URL enrichment. Gate with `pytest.skip` when `ALLURE_ENDPOINT`/`ALLURE_API_TOKEN`/`ALLURE_PROJECT_ID` are absent (see `tests/e2e/conftest.py`), and clean up via `cleanup_tracker`. — (AC: #7)

**Acceptance Criteria:**
1. Given a list of test case IDs (capped at `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE` = 100) or an `aql`/tag-filter plus paging selector, when the bulk tool is called with exactly one selector, then it fetches cases concurrently with a bounded semaphore (`MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY`) and returns compact JSON rows for the resolved IDs.
2. Given `fields` is omitted, when the bulk tool is called, then the minimal diff set (`name`, `tags`, `precondition`, `expected_result`, `steps`, `custom_fields`) is returned; given `fields` is supplied (and `depth` for steps), only those fields are populated, unrequested fields are omitted (not `null`/`[]`), unknown `fields` values are rejected locally, `depth` applies only when `steps` is requested, and `id` is always included.
3. Given one or more IDs are missing or transiently fail, when the batch is fetched, then only those entries appear as per-item errors and the rest of the batch still succeeds — the same contract as `upload_test_results`.
4. Given neither selector, both selectors, a cap violation, bad IDs, or invalid AQL, the tool rejects locally with an actionable validation error before any bulk fetch; AQL validation mirrors `search_test_cases`.
5. Given MCP/CLI/docs inspection, the tool publishes a concrete output schema, has correct read-only annotations, appears in `docs/tools.md`, has a canonical CLI route with completions, and has plain/JSON parity with `get_test_case_details`-equivalent row shapes (dedicated `MAX_BULK_TEST_CASE_DETAILS_*` constants are used, not reused launch constants).
6. Given the automated suite, focused service + tool tests pass and existing test-case/search tools remain unchanged (no behavior or schema drift).
7. Given NFR11, end-to-end tests verify the tool's execution results against a sandbox TestOps instance/project (bulk by IDs and via AQL, minimal default vs explicit projection, per-item `not_found`, and URL enrichment), gated with `pytest.skip` when sandbox credentials are absent and cleaned up via `cleanup_tracker`; CLI E2E covers the canonical route via `uv run lucius`.

## Spec Change Log

- 2026-12-18: Story created from GH issue #514 (bulk read of full test case details). Baseline `875866a`.
- 2026-12-18: Maintainer decisions applied: AQL-filter + paging selector added (exactly-one-selector rule), dedicated `MAX_BULK_TEST_CASE_DETAILS_*` constants (not reused from launch upload), `fields` defaults to minimal diff set (`name`, `tags`, `precondition`, `expected_result`, `steps`, `custom_fields`), CLI coverage required, NFR11 E2E enforced.

## Design Notes

- **Upstream contract:** There is no generated bulk-read operation in the checked-in filtered spec for test cases. The implementation bulk is a client-side concurrent fetch over the existing `GET /api/testcase/{id}` path (via `AllureClient.get_test_case` + `get_test_case_scenario` + attachment listing assembled by `SearchService.get_test_case_details`). Do not invent a bulk endpoint; if a server-side bulk is later added to TestOps, it can replace the fan-out without changing the tool's public contract.
- **Reuse `get_test_case_details`:** The bulk method should reuse the existing single-case assembly (including the `steps_source: "scenario" | "last_result"` fallback for auto-test-imported cases via `SearchService._get_scenario_from_last_result` and the deduplicated attachment collection via `SearchService._list_test_case_attachments`) rather than reimplementing it per item. This keeps scenario/last-result/attachment semantics identical between single and bulk reads.
- **Concurrency shape:** Mirror `LaunchService.add_results` (`src/services/launch_service.py:949`) — validate/normalize every item before any remote call, create `semaphore = asyncio.Semaphore(MAX_CONCURRENT_...)`, define `create_one`/`fetch_one` that holds the semaphore, `await asyncio.gather(*..., return_exceptions=True)`, then classify `BaseException` per item (re-raise `CancelledError`, map `NotFound` → `not_found`, other `AllureAPIError` → `unavailable` with retryable hint). Introduce dedicated constants `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE` (100) and `MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY` (e.g. 5–10) — do not reuse `MAX_LAUNCH_RESULT_UPLOAD_*`. When `fields` is omitted, default to the minimal diff-relevant set (`["name", "tags", "precondition", "expected_result", "steps", "custom_fields"]`) rather than the full `TestCaseDetailsOutput` — callers that need the full shape pass `fields` explicitly. Validate the cap locally before any upstream call.
- **Per-item error model:** Mirror `upload_test_results` / `LaunchResultUploadResult` — the envelope carries `succeeded` rows and `failed` entries with `index`/`test_case_id`, `code`, and `message`. Do not reuse HTTP status codes as the public error code; use stable `code` values (`not_found`, `unavailable`, `validation_error`).
- **Projection:** `fields` is an allowlist over the `TestCaseDetailsOutput` keys (e.g. `id`, `name`, `status`, `description`, `precondition`, `expected_result`, `automated`, `test_layer`, `workflow`, `links`, `issues`, `tags`, `custom_fields`, `attachments`, `steps`, `steps_source`, `url`). When `steps` is not in `fields`, `depth` is ignored (do not fetch scenarios). Validate unknown field names locally with an actionable error listing the allowed set. `id` is always included even if not listed (it's the correlation key for per-item errors).
- **Plain vs JSON parity:** Plain is a compact per-case summary (mirroring `_format_test_case_details` but one block per case, truncated when projection is narrow); JSON is the structured envelope with `items` + `errors`. Both must expose equivalent data and the same `url` enrichment via `test_case_url`.
- **Downstream stories:** GH-515 (upsert) and GH-516 (diff) depend on this story. Keep the per-item row shape stable and identical to `TestCaseDetailsOutput` so those stories can reuse it without re-parsing. GH-512's `expected_result` (empty string vs `null` vs missing) semantics must be preserved in the bulk rows.
- **AQL selector (in scope):** When the AQL/`query`+`page`/`size` selector is supplied, reuse the existing search path (`SearchService.list_test_cases`/`search_test_cases` via `AllureClient.search_test_cases_aql` / `list_test_cases`) to resolve matching IDs for that single page, then run the same bulk detail fetch. Paging params (`page` zero-based, `size` capped at 100) match `search_test_cases`. Validate AQL through the same `AllureValidationError` path as `search_test_cases` (do not reimplement parsing). Exactly one selector must be supplied — supplying neither or both is a local validation error before any search/detail call.
- **Minimal default fields:** When `fields` is omitted, default to `["name", "tags", "precondition", "expected_result", "steps", "custom_fields"]` — the diff-relevant set from the issue — rather than the full `TestCaseDetailsOutput`. This keeps the default payload bounded for the primary use case (external-source diff). Full shape is available by passing `fields` explicitly with all keys. `id` is always included even when not in `fields` (correlation key for per-item errors and upsert/diff reuse).
- **Dedicated constants:** Use `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE = 100` and `MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY` (e.g. 5–10) in `src/services/search_service.py` (or a nearby service constants location). Do not reuse `MAX_LAUNCH_RESULT_UPLOAD_BATCH_SIZE`/`MAX_LAUNCH_RESULT_UPLOAD_CONCURRENCY` from `src/services/launch_service.py` — the read path has different payload and rate-limit characteristics.
- **CLI (in scope):** Add a canonical entity/action route (e.g. `test_case get_many` or `test_case bulk_get` — prefer the existing `test_case` entity) via `src/cli/route_matrix.py`, regenerate `src/cli/data/tool_schemas.json`, `docs/mcp_manifest.json`, and `deployment/shell-completions/*` through the established generation workflow. Cover it in the `uv run lucius` E2E harness with mocked integration tests and at least one help + one execution path per NFR12–NFR15.
- **NFR11 E2E (required):** Per NFR11 (PRD), add sandbox E2E coverage that verifies tool execution results in a real TestOps instance/project — not only mocked tests. Use `tests/e2e/conftest.py` fixtures (`allure_client`, `cleanup_tracker`, `test_run_id`), skip gracefully when `ALLURE_ENDPOINT`/`ALLURE_API_TOKEN`/`ALLURE_PROJECT_ID` are absent, and clean up created test cases. Verify: bulk by explicit IDs and via AQL, minimal default vs explicit `fields` projection, per-item `not_found` for a bad ID, and `test_case_url` enrichment.
- **Do not expand scope beyond the above:** `expected_result` exposure (GH-512), custom-field pagination (GH-521/522), and bulk writes are separate concerns — don't fix them here. If `fields` includes `custom_fields`, return whatever `get_test_case_details` currently returns for that case.

## Verification

**Commands:**
- `uv run pytest tests/unit/test_search_service.py tests/integration/test_search_tools.py -q` — expected: focused search/bulk suites pass (both selectors, both projections, per-item errors, dedicated constants), no regressions on existing test-case/search tools.
- `uv run pytest tests/unit/test_output_schemas.py -q` — expected: output-schema suite passes including the new bulk output schema.
- `uv run pytest tests/unit/test_cli_route_matrix.py tests/integration/test_cli_tools.py -q` — expected: CLI route + completion checks pass for the new canonical route.
- `uv run pytest tests/e2e/test_bulk_test_case_details.py -q` — expected: passes in sandbox (or skipped locally when `ALLURE_ENDPOINT`/`ALLURE_API_TOKEN`/`ALLURE_PROJECT_ID` absent); run with `uv run --env-file .env.test pytest tests/e2e/test_bulk_test_case_details.py -q` in CI.
- `uv run ruff format --check . && uv run ruff check .` — expected: clean (run `ruff format .` to fix).
- `uv run mypy --strict src` — expected: type checking succeeds.

## Open Questions

- Should the bulk tool also accept an `aql`/tag-filter plus paging as the input selector (issue lists it as an alternative to `test_case_ids`)?
  - **Resolved (2026-12-18, Ivan):** Yes — add the AQL-filter + paging selector. Exactly one of `test_case_ids` vs `aql`/`query`+`page`/`size` must be supplied.
- What cap and concurrency values should be the default? Issue suggests 100 IDs as a cap; `add_results` uses `MAX_LAUNCH_RESULT_UPLOAD_BATCH_SIZE` / `MAX_LAUNCH_RESULT_UPLOAD_CONCURRENCY` — should the bulk read reuse the same constants or get its own `MAX_BULK_TEST_CASE_DETAILS_*` pair?
  - **Resolved (2026-12-18, Ivan):** Dedicated `MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE` (100) and `MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY` constants.
- Should `fields` default to a minimal set or to the full `TestCaseDetailsOutput` when omitted? The issue's projection example is the minimal set the caller needs for diffing; defaulting to full is simpler for ad-hoc use but costs more payload.
  - **Resolved (2026-12-18, Ivan):** Minimal diff set (`name`, `tags`, `precondition`, `expected_result`, `steps`, `custom_fields`).
- Is CLI coverage (`lucius search get-bulk` or similar) expected in this story, or should this stay MCP-only until the sync/diff stories define the CLI surface?
  - **Resolved (2026-12-18, Ivan):** CLI is in scope — add the canonical `test_case get_many`/`bulk_get` route, completions, and `uv run lucius` E2E.

## Dev Agent Record

### Agent Model Used

—

### Debug Log References

—

### Completion Notes List

—

### File List

—
