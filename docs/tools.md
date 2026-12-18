# Tool Reference

Lucius provides a suite of MCP tools categorized by feature area. All tools are optimized for AI agents and return "
Agent Hints" on failure.

Supported TestOps entity responses include browser URLs alongside stable IDs in both `plain` and `json` output. URL
coverage currently includes test cases, launches, defects, test plans, and shared steps. Settings-only and API-only
records such as test layers, custom fields, integrations, and defect matchers keep IDs only unless a stable browser
route is verified.

Successful MCP responses include `structuredContent` matching the tool's `outputSchema` in every output format.
Omitting `output_format` or setting it to `"json"` returns structured content only. Setting it to `"plain"` also
includes human-readable text alongside the same structured payload. Direct tool calls and CLI plain output
continue to return the human-readable text.

## 📁 Test Case Management

| Tool                          | Description                                                 | Key Parameters                  |
|:------------------------------|:------------------------------------------------------------|:--------------------------------|
| `create_test_case`            | Create a new test case with steps, tags, custom fields, precondition, expected result, and links. | `name`, `steps`, `tags`, `precondition`, `expected_result`, `links` |
| `update_test_case`            | Idempotently update an existing test case.                  | `test_case_id`, `name`, `steps` |
| `delete_test_case`            | Soft-delete (archive) a test case.                          | `test_case_id`, `confirm`       |
| `delete_archived_test_cases`  | Preview or permanently delete selected archived/deleted test cases. | `test_case_ids`, `confirm`      |
| `get_test_case_details`       | Retrieve complete details and attachment preparation references; call `prepare_attachment_download`, then HTTP GET the returned Lucius URL. Nested steps are returned down to `depth` (2 by default). | `test_case_id`, `depth`         |
| `get_bulk_test_case_details`  | Bulk read of full test case details. Accepts either `test_case_ids` (max 100) or an `aql`/`query` + `page`/`size` selector (exactly one). Returns `items` + per-item `errors` (not batch failure), bounded semaphore. `fields` defaults to minimal diff set `[name, tags, precondition, expected_result, steps, custom_fields]` (id always included); unknown fields rejected. `depth` applies only when `steps` is requested. | `test_case_ids` or `aql`/`query`+`page`/`size`, `fields`, `depth` |
| `get_test_case_custom_fields` | Retrieve only custom field values for a test case.          | `test_case_id`                  |
| `upsert_test_case`            | Idempotent upsert keyed on `{tag}` or `{custom_field + value}`. 0 matches → create; 1 match → minimal-diff update (steps only when signatures differ); >1 → conflict. `confirm=false` (default) is preview/dry-run; `confirm=true` writes. Field-omission: omitted/null = leave alone, ""/[] = clear. `on_possible_duplicate: skip` (default) prevents twins. | `key` (`tag` or `custom_field`+`value`), desired state, `confirm`, `on_possible_duplicate` |

## ⚙️ Automation Generation

| Tool                 | Description                                                        | Key Parameters                         |
|:---------------------|:-------------------------------------------------------------------|:---------------------------------------|
| `generate_test_code` | Generate current, framework-specific code from a TestOps test case. | `test_case_id`, `language`, `framework` |

`generate_test_code` requires both `language` and `framework`. Languages are Java, Python, TypeScript, JavaScript,
Kotlin, PHP, and .NET. Frameworks are constrained per language: Java (JUnit 5, JUnit 4, TestNG, Cucumber); Python
(Behave, Pytest, Pytest BDD); TypeScript (CodeceptJS, Cucumber, Jasmine, Jest, Mocha, Playwright, Vitest,
WebdriverIO, ZeroStep); JavaScript (the same list except ZeroStep); Kotlin (JUnit 5, JUnit 4, TestNG); PHP (PHPUnit,
Codeception); and .NET (NUnit, XUnit, SpecFlow). The existing `python`/`pytest`, `ts`/`playwright`, and `java`/`junit`
aliases remain accepted.

Use the optional `metadata` list to select from Name, Tags, Custom fields, Members, Issues, and Scenario. If omitted,
Lucius selects Name, Tags, Custom fields, and Scenario; pass `[]` to synchronize none of them. Structured JSON output
returns the resolved canonical metadata list.

## 🔍 Search & Discovery

| Tool                | Description                                            | Key Parameters                |
|:--------------------|:-------------------------------------------------------|:------------------------------|
| `list_test_cases`   | List test cases in a project with pagination.          | `page`, `size`, `name_filter` |
| `search_test_cases` | Advanced search using simple query or AQL.             | `query`, `aql`                |
| `get_custom_fields` | List available custom fields and their allowed values. | `name` (filter)               |
| `list_integrations` | List configured issue trackers (Jira, GitHub).         | `project_id`                  |
| `get_project`      | Resolve a project by name or list accessible projects. | `name` (optional)             |

## 🔄 Shared Steps

| Tool                 | Description                                   | Key Parameters                   |
|:---------------------|:----------------------------------------------|:---------------------------------|
| `create_shared_step` | Create a reusable sequence of steps.          | `name`, `steps`                  |
| `list_shared_steps`  | Find existing shared steps.                   | `search`, `page`                 |
| `update_shared_step` | Update an existing shared step library entry. | `step_id`, `name`                |
| `delete_shared_step` | Soft-delete (archive) a shared step.          | `step_id`, `confirm`             |
| `delete_archived_shared_steps` | Preview or permanently delete selected archived shared steps. | `shared_step_ids`, `confirm`    |
| `link_shared_step`   | Reference a shared step within a test case.   | `test_case_id`, `shared_step_id` |
| `unlink_shared_step` | Remove a shared step reference.               | `test_case_id`, `shared_step_id` |

## 🏷️ Test Layers & Custom Fields

| Tool                        | Description                                      | Key Parameters            |
|:----------------------------|:-------------------------------------------------|:--------------------------|
| `list_test_layers`          | List available test layers (Unit, E2E, etc.).    | N/A                       |
| `create_test_layer`         | Define a new taxonomy layer.                     | `name`                    |
| `update_test_layer`         | Update an existing test layer name.              | `layer_id`, `name`        |
| `delete_test_layer`         | Remove a test layer.                             | `layer_id`, `confirm`     |
| `list_test_layer_schemas`   | List automatic layer mapping schemas.            | N/A                       |
| `create_test_layer_schema`  | Create a new layer mapping schema.               | `key`, `test_layer_id`    |
| `update_test_layer_schema`  | Update an existing schema.                       | `schema_id`, `key`        |
| `delete_test_layer_schema`  | Remove a schema.                                 | `schema_id`, `confirm`    |
| `list_custom_field_values`  | List allowed values for a specific custom field. | `custom_field_id`         |
| `create_custom_field_value` | Add a new option to a custom field.              | `name`, `custom_field_id` |
| `update_custom_field_value` | Update an existing custom field value name.      | `cfv_id`, `name`          |
| `delete_custom_field_value` | Remove a custom field value option.              | `cfv_id`, `confirm`       |
| `delete_unused_custom_fields` | Remove project custom fields unused by test cases. | `confirm`                |

## 🧭 Test Hierarchy

| Tool                         | Description                                              | Key Parameters               |
|:-----------------------------|:---------------------------------------------------------|:-----------------------------|
| `create_test_suite`          | Create a new suite node (top-level or nested) in a tree. | `name`, `tree_id`, `parent_suite_id` |
| `list_test_suites`           | List suite hierarchy for a project tree.                 | `tree_id`, `include_empty`   |
| `assign_test_cases_to_suite` | Move/attach test cases to a target suite path.           | `suite_id`, `test_case_ids`, `tree_id` |
| `delete_test_suite`          | Delete/cleanup an obsolete hierarchy suite node.          | `suite_id`, `confirm` |

## 🚀 Launch Management

| Tool                         | Description                                                     | Key Parameters |
|:-----------------------------|:----------------------------------------------------------------|:---------------|
| `create_launch`              | Create a new test execution launch.                             | `name`, `tags` |
| `list_launches`              | View compact launch discovery metadata; items intentionally omit statistics, defect counts, environments, jobs, and manual-workflow guidance. | `page`, `size` |
| `get_launch`                 | Get one exact launch. Set `include_execution_results=true` for complete compact result views, all active project trees, snapshot state, and safe partial-read diagnostics. | `launch_id`, `include_execution_results`, `tree_id` |
| `upload_test_results`        | Append externally produced test results to a launch concurrently. | `launch_id`, `results` |
| `attach_file_to_launch`      | Attach a file to an existing launch. `push` returns a short-lived, one-use HTTPS URL for raw bytes; `pull` reads a regular file below the configured import root. Push currently supports one HTTP MCP process only. | `launch_id`, `name`, `transfer_mode`, `content_type` or `source_path` |
| `list_launch_test_results`   | List result-level launch data including manual flag, status, assignee, and tester. | `launch_id`, `manual_only`, `failed_only` |
| `rerun_test_results_manually` | Schedule manual reruns for selected failed launch results.      | `launch_id`, `result_ids`, `assignees` |
| `start_manual_test_session`  | Create a manual execution session for a launch.                 | `launch_id`, `environment` |
| `submit_manual_test_results` | Resolve an existing launch manual result in place. A body can include expected and attachment children, so one resolve writes each step's status and evidence. | `test_session_id`, `results` |
| `add_test_result_attachment` | Upload result evidence and return attachment IDs for manual-step evidence references. | `test_result_id`, `attachment` |

When execution results are included, each compact result row's `id` is the exact Test Result ID: follow it with
`get_test_result(test_result_id=<row.id>)` for details and the separate attachment/evidence workflow. The expanded
launch response is intentionally a point-in-time snapshot for open launches; it exhausts supported pages without
caller page controls. Omit `tree_id` to resolve all active project trees, or provide one verified tree ID to limit the
expansion.

Optional upstream response schema errors return `partial=true` with an `upstream_schema_error` entry in
`unavailable_sections`. Successfully collected data and earlier pages are retained; `items_retrieved` records
the collected count for paginated sections. The authoritative core launch read remains fatal on failure.

For `attach_file_to_launch(transfer_mode="push")`, run persistent HTTP MCP behind an externally reachable HTTPS URL
and set `LAUNCH_ATTACHMENT_UPLOAD_PUBLIC_BASE_URL`. The returned URL accepts exactly one raw `POST` with the declared
`Content-Type`; it needs no Allure bearer token. This interim capability broker is deliberately single-replica only;
horizontal scaling is deferred in [D-12-7](../specs/implementation-artifacts/deferred-work.md). For `pull`, configure
`LAUNCH_ATTACHMENT_IMPORT_ROOT`; Lucius only accepts regular, non-symlinked files beneath that directory.

## ✅ Test Result Management

| Tool | Description                                                                                                                             | Key Parameters |
|:-----|:----------------------------------------------------------------------------------------------------------------------------------------|:---------------|
| `get_test_result` | Read one exact Test Result with curated execution evidence and typed attachment preparation references. Call `prepare_attachment_download`, then HTTP GET the returned Lucius URL. | `test_result_id` |
| `prepare_attachment_download` | Prepare a verified attachment for a one-time, short-lived download. HTTP GET the returned Lucius URL before expiry without an Allure bearer token. | `attachment_id`, `attachment_kind`, owner ID |

## 📋 Test Plan Management

| Tool                       | Description                                         | Key Parameters                              |
|:---------------------------|:----------------------------------------------------|:--------------------------------------------|
| `create_test_plan`         | Create a new test plan (manual or dynamic).         | `name`, `test_case_ids`, `aql_filter`       |
| `update_test_plan`         | Update plan metadata (name).                        | `plan_id`, `name`                           |
| `manage_test_plan_content` | Add/remove test cases or update AQL filter.         | `plan_id`, `add_ids`, `remove_ids`, `aql`   |
| `list_test_plans`          | List test plans with pagination.                    | `page`, `size`                              |
| `run_test_plan`            | Start a launch from an existing test plan.          | `plan_id`, `launch_name`, `tags`            |
| `delete_test_plan`         | Soft-delete (archive) a test plan.                  | `plan_id`                                   |

Curate a plan with `create_test_plan` and `manage_test_plan_content`, then start execution with `run_test_plan`:
it starts a launch from the plan's current selection (the same simplified `tags`, `links`, and `issues`
conventions as `create_launch` apply) and returns the launch URL for follow-up through `get_launch` and
`list_launch_test_results`. Starting a launch is reversible via `delete_launch`, so no confirmation gate is required.

## 🐛 Defect Management

| Tool                     | Description                                                        | Key Parameters                          |
|:-------------------------|:-------------------------------------------------------------------|:----------------------------------------|
| `create_defect`          | Create a new defect in the current project.                        | `name`, `description`                   |
| `get_defect`             | Retrieve detailed information about a specific defect.             | `defect_id`                             |
| `update_defect`          | Update a defect's name, description, or open/closed status.        | `defect_id`, `name`, `closed`           |
| `delete_defect`          | Permanently delete a defect and its matchers.                      | `defect_id`, `confirm`                  |
| `list_defects`           | List all defects in the current project.                           | N/A                                     |
| `link_defect_to_test_case` | Link a defect to a test case using a shared issue mapping.         | `defect_id`, `test_case_id`, `issue_key`, `integration_id`, `integration_name` |
| `unlink_issue_from_test_case` | Unlink an issue from a test case (idempotent).                  | `test_case_id`, `issue_id`                  |
| `list_defect_test_cases` | List test cases currently linked to a defect.                      | `defect_id`, `page`, `size`             |
| `create_defect_matcher`  | Create an automation rule to auto-link failures to a defect.       | `defect_id`, `name`, `message_regex`    |
| `update_defect_matcher`  | Update a matcher's name or regex patterns.                         | `matcher_id`, `name`, `message_regex`   |
| `delete_defect_matcher`  | Permanently delete a defect matcher.                               | `matcher_id`, `confirm`                 |
| `list_defect_matchers`   | List all matchers for a given defect.                              | `defect_id`                             |
