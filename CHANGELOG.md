# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), but with `v` prefix in the version header,
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

## [v0.18.3] - 2026-12-28

### Changed
- Updated locked runtime dependencies, including cyclopts 5.10.0 (#561).
- Updated locked tooling dependencies, including openapi-generator-cli 7.29.0 (#560).
- Updated GitHub Actions dependencies: softprops/action-gh-release 3.1.1 (#562).

## [v0.18.2] - 2026-12-26

### Changed
- Updated locked runtime dependencies, including cyclopts 5.9.0, starlette 1.11.2, fastmcp 4.2.11, and authlib 1.10.0 (#558).

## [v0.18.1] - 2026-12-26

### Changed
- Updated locked runtime dependencies, including urllib3 2.8.1 (security), authlib 1.9.12, and platformdirs 4.16.0 (#553).
- Updated locked tooling dependencies, including faker 40.83.0, mypy 2.5.0, and ruff 0.17.8 (#552).
- Updated GitHub Actions dependencies: actions/upload-pages-artifact 5.0.1 and softprops/action-gh-release 3.0.6 (#551).
- Updated docutils to 0.23.1 (#554).

## [v0.18.0] - 2026-12-18

### Added
- `upsert_test_case` tool for idempotent create-or-update of test cases by external key (#547).
- `get_bulk_test_case_details` tool for bulk reading full test case details with concurrency control (#544).
- `create_test_case` now accepts `precondition`, `expected_result`, and `links` to set case-level expected results and links at creation time (#541).
- Targeted archived test case and shared step deletion with preview mode via `delete_archived_test_cases` (#529).

### Changed
- PR checks now include stacked-branch validation for dependent feature branches (#548).

### Fixed
- `get_test_case_details` now returns `expected_result` and all audited writable fields (`automated`, `test_layer`, `workflow`, `links`, `issues`) so every field written by `update_test_case` is readable back (#542).
- `upload_test_results` preserves result tags and links, honors the `manual` flag, and rejects unsupported fields before creating results (#533).
- `update_test_case` now reports persisted changes rather than requested values in its output (#534).
- `upload_test_results` uses the linked test case name when result `name`/`full_name` is omitted and `get_test_result` enriches `test_case.name` when the API returns null (#535).
- Prevent null step fields from being saved as the string "None" when updating test case steps (#536).
- Restore the original scenario when partial step recreation fails during `update_test_case` (#537).
- Paginate custom field and custom field value lookups to handle projects with many custom fields (#538).
- Validate unknown custom field values and handle failed custom field fetches gracefully (#539).
- Validate all inputs before writing issue links to avoid half-applied link state in `update_test_case` (#540).
- Validate steps in `update_test_case` and create nested steps correctly in `create_test_case` (#530).

## [v0.17.9] - 2026-12-14

### Changed
- Updated locked runtime dependencies, including Cyclopts 5.7.4, FastMCP 4.2.8, platformdirs 4.14.10, and Uvicorn 0.56.0 (#509).
- Updated locked tooling dependencies, including Ruff 0.17.7 and zstandard 0.26.0 (#508).

## [v0.17.8] - 2026-12-09

### Fixed
- `get_test_case_details` returns nested steps in its JSON output, not only the top level, as the plain output already did. The new `depth` parameter (2 by default; 1 is the top level only) sets how many levels it returns, and a step whose nested steps are cut off reports their number in `omitted_steps` (#506).

## [v0.17.7] - 2026-12-08

### Fixed
- `get_test_case_details` returns the steps of the latest test result for a test case created from uploaded autotest results, which has no scenario of its own, and reports it as `steps_source: "last_result"`.

## [v0.17.6] - 2026-12-07

### Changed
- Updated locked runtime dependencies, including Cyclopts 5.7.2, cryptography 51.0.1, filelock 4.3.0, platformdirs 4.14.9, pydantic-settings 2.16.4, Uvicorn 0.55.0, and Authlib 1.9.11 (#501, #502).
- Updated locked tooling dependencies, including Faker 40.69.0 (#500).

## [v0.17.5] - 2026-12-03

### Changed
- Updated locked runtime dependency `cryptography` to 51.0.0 and removed Windows ARM64 pinning now that wheels are available (#497).

## [v0.17.4] - 2026-11-30

### Changed
- Added Python 3.15 PyPI classifier (#492).
- Updated locked runtime dependencies, including Cyclopts 5.5.3, FastMCP 4.2.6, httpx 0.29.0, and Authlib 1.9.10 (#494).
- Updated locked tooling dependencies, including Faker 40.63.0 and OpenAPI Generator CLI 7.28.0 (#493).

## [v0.17.3] - 2026-11-23

### Changed
- Updated locked runtime dependencies, including Cyclopts 5.5.2, FastMCP 4.2.3, Pydantic 2.14.4, Authlib 1.9.9, platformdirs 4.14.8, pydantic-settings 2.16.3, and python-multipart 0.0.34 (#490).
- Updated locked tooling dependencies, including Ruff 0.17.6 (#489).

## [v0.17.2] - 2026-11-20

### Fixed
- Allow Dependabot PRs to skip CLI build checks without failing the Python version contract test (#487).

## [v0.17.1] - 2026-11-16

### Changed
- Updated locked runtime dependencies, including Cyclopts 5.4.2, FastMCP 4.1.8, Umami Analytics 1.1.0, OpenTelemetry API 1.45.2, and dnspython 2.9.2 (#482, #483, #484).
- Updated locked tooling dependencies, including Faker 40.54.0, pytest-asyncio 1.5.0, and Ruff 0.17.5 (#481).

## [v0.17.0] - 2026-11-09

### Changed
- Updated locked runtime dependencies, including FastMCP 4.1.6, Pydantic 2.14.3, Authlib 1.9.5, Cyclopts 5.3.3, and platformdirs 4.14.5 (#479).
- Updated locked tooling dependencies, including Ruff 0.17.4 and OpenAPI Generator CLI 7.27.0 (#478).
- Updated release pipeline actions to docker/login-action 4.8.0 and softprops/action-gh-release 3.0.4 (#477).

## [v0.16.9] - 2026-11-05

### Changed
- Updated locked runtime and tooling dependencies, including Cyclopts 5.3.2, Starlette 1.10.0, python-dateutil 4.0.0, pydantic-settings 2.16.2, and pytest 9.2.0 (#474, #475).
- Grouped Dependabot dependency updates into consolidated production and development groups (#473).

## [v0.16.8] - 2026-11-02

### Changed
- Dropped Python 3.10 runtime support; the minimum supported Python is now 3.11 so the locked filelock security update can be installed (#471).
- Updated locked runtime and tooling dependencies, including FastMCP 4.1.4, Pydantic 2.14.2, Ruff 0.17.3, and joserfc 1.7.6 (#464, #465, #466, #467, #468, #470).

### Security
- Updated locked filelock from 4.1.0 to 4.2.4 for the CVE-2026-112908/112911/112910/112915/112939/112909/112941 series (fixed upstream in filelock 4.2.1, which requires Python 3.11) (#471).

## [v0.16.7] - 2026-10-28

### Added
- Experimental Python 3.15 runtime and CLI build support (#461).

### Changed
- Updated locked runtime and tooling dependencies, including FastMCP 4.1.3, Authlib 1.9.1, and Ruff 0.17.2 (#460).

### Security
- Updated vulnerable dependencies, including filelock, virtualenv, and OpenTelemetry API (#462).

## [v0.16.6] - 2026-10-21

### Changed
- Updated locked runtime and tooling dependencies, including FastMCP 4.1.0, MCP 2.2.0, Cyclopts 4.25.3, Faker 40.43.0, OpenAPI Generator CLI 7.26.0, and Ruff 0.17.0 (#449, #450).
- Updated artifact uploads in build, test, and release workflows to actions/upload-artifact 7.0.2 (#444).

## [v0.16.5] - 2026-10-12

### Fixed
- Preserve structured MCP content when tools return plain-text output (#437).
- Expanded `get_launch` now preserves successfully collected data and continues independent reads when optional responses fail schema validation, returning sanitized completeness diagnostics (#439).

## [v0.16.4] - 2026-10-06

### Changed
- Updated locked runtime and tooling dependencies, including cryptography 50.0.2 and virtualenv 21.7.13 (#432, #433).

## [v0.16.3] - 2026-10-01

### Changed
- Updated PyJWT from 2.13.0 to 2.15.0 (#425).

## [v0.16.2] - 2026-09-28

### Changed
- Updated locked runtime and tooling dependencies (#422).

### Fixed
- Select the active macOS compiler and SDK when building CLI packages (#423).

## [v0.16.1] - 2026-09-23

### Added
- `submit_manual_test_results` now supports manual step evidence attachments in existing result submissions (#415).

### Removed
- Removed `add_test_step_attachment`; submit manual step evidence through attachment steps in `submit_manual_test_results` (#415).

## [v0.16.0] - 2026-09-23

### Added
- `run_test_plan` tool that starts a launch directly from a curated test plan with optional issues, links, and tags, plus the matching `lucius test_plan run` CLI route (#410).
- `attach_file_to_launch` tool for attaching files to existing TestOps launches through remote-safe push and shared-volume pull workflows, with streamed, bounded uploads (#411).
- Configurable attachment upload size limit via the `ATTACHMENT_MAX_FILE_BYTES` setting, preserving the existing 10 MiB default (#407).

### Changed
- `add_test_step_attachment` step selection now matches only the result's own execution steps: `step_name` must match a runtime step (its step or attachment text) and test-case step names are no longer selectable once a scenario exists; attachment IDs resolve anywhere in the scenario tree, including nested attachment nodes. Test-case steps that were never part of the result's submitted scenario are no longer appended to it. Rich-text step bodies (`bodyJson`) degrade to plain text while the scenario is rewritten (#412).

### Fixed
- `add_test_step_attachment` no longer merges the test case's steps into the patched scenario (which duplicated every expected result) and now preserves `expected_body`/`attachment` node types, existing attachment references, durations, and parameters when rebuilding the scenario, so earlier step attachments survive repeated calls (#412).

## [v0.15.7] - 2026-09-21

### Changed
- Updated locked runtime and tooling dependencies, including FastMCP 4.0.5, Faker 40.39.0, Ruff 0.16.8, Uvicorn 0.53.0, and urllib3 2.8.0, and refreshed Docker build actions (#405).

## [v0.15.6] - 2026-09-17

### Changed
- Updated locked runtime and tooling dependencies (#394).

## [v0.15.5] - 2026-09-09

### Changed
- Updated the `httpx2` and `httpcore2` dependencies from 2.10.0 to 2.12.0 (#387).

## [v0.15.4] - 2026-09-08

### Changed
- Updated runtime and tooling dependencies, including FastMCP 4.0.2, MCP 2.1.1, Cyclopts 4.24.0, Faker 40.38.0, Platformdirs 4.11.7, and Ruff 0.16.6 (#384).
- Updated end-to-end coverage for MCP 2.x compatibility (#385).

## [v0.15.3] - 2026-09-02

### Fixed
- Fixed the Windows `auth status` path handling in the CLI (#374).

## [v0.15.2] - 2026-09-01

### Changed
- Improved CLI startup and attachment-download context isolation by lazy-loading the auth validation client and moving direct-CLI state into a dedicated utility (#371).

### Fixed
- Hardened test-suite deletion polling to handle asynchronous hierarchy deletion reliably (#372).

## [v0.15.1] - 2026-08-31

### Changed
- Updated locked runtime and tooling dependencies, including Cyclopts 4.23.3, Faker 40.37.0, OpenAPI Generator CLI 7.25.0, Platformdirs 4.11.5, and Ruff 0.16.5 (#369).

## [v0.15.0] - 2026-08-28

### Added
- Added `get_test_result` to retrieve complete TestOps result details, including execution evidence, fixtures, custom fields, environment, members, test keys, issues, retries, history, defects, and attachment references (#353).
- Added `prepare_attachment_download` to securely prepare one-time, short-lived, bearer-token-free attachment download URLs (#356, #357).

### Changed
- Added opt-in complete execution results, project trees, and snapshot diagnostics to `get_launch` responses (#359).

### Fixed
- Removed upstream storage keys from test-result attachment outputs so attachments use the verified download workflow (#358).

## [v0.14.4] - 2026-08-24

### Changed
- Updated locked runtime and tooling dependencies, including Cyclopts 4.23.1, Mypy 2.3.1, Python JSON Logger 4.2.0, Ruff 0.16.4, and Uvicorn 0.52.4, and upgraded the Docker Buildx workflow action (#351).

## [v0.14.3] - 2026-08-17

### Changed
- Updated the Starlette runtime dependency to 1.6.0 and synchronized the locked dependencies (#343).

## [v0.14.2] - 2026-08-12

### Changed
- Declared and validated support for Python 3.10 through 3.14 across the runtime, packaging, and CI workflows (#331).
- Updated cryptography to 50.0.0 and synchronized the locked dependencies (#334).
- Updated the Starlette runtime dependency to 1.4.1 (#337).

## [v0.14.1] - 2026-08-03

### Changed
- Updated locked dependencies and release workflow actions, including Docker registry login and PyPI publishing actions (#329).

## [v0.14.0] - 2026-07-30

### Changed
- Made `list_launches` item output compact and moved rich launch statistics, defect counts, environment, jobs, and manual execution guidance to exact-ID `get_launch` responses. This is a breaking output-contract change (#318).

## [v0.13.2] - 2026-07-28

### Changed
- Consolidated and updated project dependencies (#315).

### Fixed
- Ordered absent launch status values after concrete statuses in launch status unions (#314).

## [v0.13.1] - 2026-07-21

### Added
- Added configurable language, framework, and metadata synchronization selections to `generate_test_code`, with compatibility validation and backward-compatible aliases (#305).

## [v0.13.0] - 2026-07-21

### Added
- Added `get_project` to discover accessible projects and resolve project IDs by name (#301).
- Added `generate_test_code` to create framework-specific automation snippets from TestOps test cases (#302).

## [v0.12.3] - 2026-07-20

### Changed
- Updated locked Python dependencies, including Cyclopts 4.22.0, Faker 40.31.0, Mypy 2.3.0, Platformdirs 4.10.1, and Ruff 0.15.22 (#299).
- Updated GitHub Actions dependencies for release and MCPB workflows (#299).

## [v0.12.2] - 2026-07-18

### Changed
- Published accurate MCP tool output schemas in the MCP registry and documentation manifest (#288).
- Refined structured MCP output schema contracts across tool responses (#289).

## [v0.12.1] - 2026-07-17

### Changed
- Updated the MCP runtime dependency to 1.28.1 (#282).
- Synchronized the MCP manifest release workflow (#283).
- Updated download badges and weekly download metrics (#280, #281).

### Fixed
- Corrected launch deletion semantics (#284).
- Improved MCPB validation to inspect FastMCP tools (#285).
- Hardened authentication response handling (#286).

## [v0.12.0] - 2026-07-15

### Added
- Added `upload_test_results` to append externally produced test results to an existing launch with concurrent batch processing and per-result failure reporting (#271).
- Added `unlink_issue_from_test_case` for idempotent issue-link removal from test cases by issue key or internal link ID (#272).

### Changed
- Updated locked runtime and tooling dependencies, including FastMCP 3.4.4, Cyclopts 4.21.0, Mypy 2.2.0, Ruff 0.15.21, and Uvicorn 0.51.0 (#278).

## [v0.11.0] - 2026-07-06

### Added
- Added launch manual execution tools for listing results, scheduling manual reruns, starting manual sessions, submitting manual results, and uploading evidence to manual results and steps (#263).

### Changed
- Updated locked runtime and tooling dependencies, including `joserfc` 1.6.8 and `ruff` 0.15.20 (#252, #254, #264, #265).

## [v0.10.6] - 2026-06-22

### Changed
- Updated GitHub Actions workflow dependencies, including `actions/checkout` 7.0.0 and `softprops/action-gh-release` 3.0.1, and refreshed locked tooling dependencies including Cyclopts 4.18.0, Faker 40.23.0, Pytest 9.1.1, and Ruff 0.15.18 (#249).

## [v0.10.5] - 2026-06-20

### Changed
- Pinned non-Windows `cryptography` builds to `48.0.1` to avoid the OpenSSL scan failure while preserving the Windows ARM64 wheel pin (`46.0.3`) (#239).

## [v0.10.4] - 2026-06-20

### Changed
- Updated locked runtime dependencies, including `cryptography` 49.0.0, `pydantic-settings` 2.14.2, and `PyJWT` 2.13.0 (#235, #236, #237).

## [v0.10.3] - 2026-06-15

### Changed
- Updated locked runtime and tooling dependencies, including Starlette 1.3.1, Uvicorn 0.49.0, Pytest 9.1.0, OpenAPI Generator CLI 7.23.0, and Umami Analytics 1.0.0 (#227, #228, #229, #230, #231).

## [v0.10.2] - 2026-06-08

### Changed
- Added repo-local `uv sync --all-extras` and pre-commit hook bootstrap steps to the development and release preparation workflow documentation (#218).
- Updated locked runtime and GitHub Actions dependencies, including the release, CI, Docker, Pages, and CLI build workflows (#225).

## [v0.10.1] - 2026-06-03

### Changed
- Updated locked runtime and workflow dependencies, including Starlette 1.2.1 and the GitHub Actions Python setup flow used across CI and release automation (#215, #216).

### Fixed
- Improved AQL normalization, project-context defect issue linking, launch search fallback behavior, and `delete_test_plan` tool coverage/registration (#207).

## [v0.10.0] - 2026-05-31

### Changed
- Flattened telemetry event names to the stable `startup`, `tool_use`, and `tool_error` taxonomy while preserving deployment method, tool name, and error category in payload fields (#206).

## [v0.9.2] - 2026-05-26

### Changed
- Updated locked runtime and tooling dependencies, including Cyclopts 4.16.0, FastMCP 3.3.1, Idna 3.15, Mypy 2.1.0, Ruff 0.15.14, and Uvicorn 0.48.0 (#204).
- Updated GitHub Actions dependencies for Docker publishing and changelog extraction (`docker/login-action`, `docker/build-push-action`, `docker/setup-buildx-action`, and `mindsers/changelog-reader-action`) (#194, #195, #204).

## [v0.9.1] - 2026-05-19

### Changed
- Updated locked dependency versions for `authlib`, `cyclopts`, `pydantic-settings`, `python-multipart`, and `uvicorn` (#192).

## [v0.9.0] - 2026-05-12

### Added
- Added a standalone `lucius` CLI with packaged binaries, route mapping, and shell completion support for direct tool execution outside MCP clients (#85).
- Added persistent CLI authentication with `lucius auth` and native per-user config storage (#162).
- Added `lucius list` for discovering available entities and commands from the CLI (#163).
- Added `lucius install-completions` for shell completion installation across supported shells (#165).
- Added short CLI entity aliases for faster command entry (#167).
- Added TestOps entity URLs to tool responses so CLI and MCP users can jump directly to created or updated resources (#177).
- Added a release workflow feature flag to control CLI artifact publishing behavior in CI/CD (#126).
- Added MCP registry publication preparation, including metadata refresh tooling and release workflow updates (#178).
- Added comprehensive CLI E2E coverage for local and entity commands executed through `uv run lucius` (#176).

### Changed
- Unified output formats across CLI commands and MCP tools (`json`, `table`, `csv`, `plain`) and made structured JSON the default tool output format (#97, #159).
- Enabled XDG-based CLI caching to improve startup performance and artifact reuse in builds (#96).
- Refactored the CLI entrypoint into dedicated routing, runtime, formatting, schema loading, and command modules (#161).
- Improved CLI JSON output formatting for readability (#164).
- Made date values human-readable in CLI table output (#166).
- Improved quick-start, CLI, setup, development, and root README documentation for clearer setup and usage guidance (#94, #95, #175).
- Expanded unit and E2E test reliability for CLI, runtime auth, and cleanup flows (#160, #173).
- Updated runtime and tooling dependencies, including `pydantic`, `pydantic-settings`, `cyclopts`, `ruff`, `mypy`, `platformdirs`, `allure-pytest`, `uvicorn`, `authlib`, `openapi-generator-cli`, `pre-commit`, `urllib3`, and `python-multipart` (#158, #168, #169, #170, #171, #172, #184, #185).

### Fixed
- Fixed CI/release packaging so CLI binaries are included in release assets with correct versioned artifact naming (#100, #102).
- Fixed CLI E2E subprocess handling to use a dynamic Python version instead of a hardcoded interpreter path (#99).
- Improved CLI build pipeline reliability and optimization in CI checks (#88).

## [v0.8.3] - 2026-04-20

### Changed
- Updated dependency versions across runtime, tooling, and CI workflows, including `fastmcp`, `python-multipart`, `ruff`, `pytest`, `faker`, `respx`, and `actions/cache` (#142, #144, #145, #146, #147, #148, #149, #151).

## [v0.8.2] - 2026-04-13

### Added
- Added a Pages workflow for publishing tool registry from CI (#98).
- Added a CI workflow to combine Dependabot pull requests into consolidated dependency updates (#116).

### Changed
- Expanded Python 3.13 support across CI, packaging checks, and release workflows (#87, #101).
- Updated runtime, tooling, and workflow dependencies, including `cryptography`, `softprops/action-gh-release`, and lockfile refreshes (#129, #130, #131, #140).

## [v0.8.1] - 2026-04-08

### Changed
- Updated runtime, tooling, and workflow dependencies across the release window, including FastMCP, Uvicorn, Cyclopts, Ruff, Pytest-Cov, Starlette, `softprops/action-gh-release`, `docker/login-action`, and lockfile dependency refreshes (#89, #90, #91, #93, #103, #104, #105, #117, #124).

### Fixed
- Hardened telemetry identity handling using installation-scoped HMAC protection with transparent telemetry configuration and documentation improvements (#125).

## [v0.8.0] - 2026-03-09

### Added
- Added MCP manifest documentation for tool exposure and usage guidance (#74).
- Added tool registry documentation updates for MCP clients (#79).

### Changed
- Updated GitHub Actions dependencies for artifact handling and Docker build support (`actions/upload-artifact`, `actions/download-artifact`, `docker/setup-qemu-action`, `docker/setup-buildx-action`) (#75, #76, #77, #78).

## [v0.7.2] - 2026-03-09

### Changed
- Updated project security policy documentation in `SECURITY.md` (#71).

### Security
- Tightened GitHub Actions workflow permissions to enforce least-privilege defaults (#72).

## [v0.7.1] - 2026-03-08

### Changed
- Upgraded core and development dependencies, including FastMCP 3, Uvicorn 0.41.0, Pydantic Settings 2.13.1, Rich 14.3.3, Faker 40.8.0, Ruff 0.15.5, and OpenAPI Generator CLI 7.20.0 (#57, #64, #65, #66, #67, #68, #69).
- Updated GitHub Actions dependencies used in CI and release workflows (`actions/setup-node`, `actions/checkout`, `docker/login-action`, `docker/build-push-action`, `softprops/action-gh-release`) (#59, #60, #61, #62, #63).
- Refined Dependabot automation configuration for dependency maintenance (#58).

### Fixed
- Corrected a README documentation issue (#56).

## [v0.7.0] - 2026-03-08

### Added
- `delete_test_case` support for archived test case cleanup workflows (#52).
- `delete_test_suite` tool to remove obsolete hierarchy suites (#53).
- Anonymous telemetry collection for MCP tool usage and runtime metadata (#49).

### Changed
- Tool schemas now include richer annotation hints to improve client-side guidance (#54).

### Fixed
- Integration selection logic for linked issues in test case workflows (#50).
- Flaky E2E coverage for test-layer update scenarios was stabilized (#51).

## [v0.6.1] - 2026-02-16

### Changed
- Changelog update protocol now enforces Keep a Changelog 1.1.0 sections and release-link rules (#XX).
- Release preparation instructions now include concrete `v0.6.1` branch/tag and version bump examples (#XX).

## [v0.6.0] - 2026-02-15

### Added
- Test plan management tools for creating, listing, and updating test plans (#37).
- `delete_test_plan` tool to remove obsolete test plans with idempotent behavior (#38).
- Test hierarchy management tools for organizing and maintaining test trees (#39).
- Defect lifecycle management tools for creating, updating, and retrieving defects (#40).
- Defect-to-test-case linking support in defect and test case workflows (#42).

### Fixed
- Launch result uploads now handle entity cleanup more reliably in E2E and integration coverage (#43).

## [v0.5.0] - 2026-02-12

### Added
- `delete_launch` tool to archive obsolete launches with idempotent outcomes (Story 5.3) (#34).
- `close_launch` and `reopen_launch` tools to manage launch lifecycle transitions and surface launch status details (Story 5.4) (#33).
- Bundle-runtime E2E lifecycle coverage that unpacks generated `.mcpb` artifacts and validates MCP startup/handshake from unpacked content (Story 4.6) (#35).
- `e2e` pytest marker registration and `scripts/full-test-suite.sh` to standardize full validation execution (#35).

### Changed
- Launch tool manifest definitions updated to expose lifecycle operations in MCP bundles (`deployment/mcpb/manifest.python.json`, `deployment/mcpb/manifest.uv.json`) (#33, #34).
- Release preparation protocol updated with explicit environment/branch setup and manual PR creation guidance (#32).
- Story and sprint tracking artifacts updated to mark Story 4.6 as completed (#35).

### Fixed
- Attachment discriminator parsing in `AllureClient` now normalizes DTO entity names for scenario step attachment deserialization (#32).
- `create_test_case` tool documentation updated to include `test_layer_id` argument guidance (#32).
- Re-enabled unit coverage for scenario-step attachment parsing regression (`tests/unit/test_client.py`) (#32).

## [v0.4.1] - 2026-02-09

### Added
- Pull request template for standardized contributions (#29).
- Security policy documentation (SECURITY.md) (#28).
- GitHub issue templates for bug reports and feature requests (#27).
- Code of conduct documentation (CODE_OF_CONDUCT.md) (#26).

### Fixed
- Test case step creation now correctly uses step with expected result instead of sub-steps for expected results (#30).

## [v0.4.0] - 2026-02-06

### Added
- CRUD support for project-level custom field values (#18).
- Issue linking and unlinking support for test cases (Story 3-12) (#17).
- Integration filtering by project for issue linking (#22).
- Support for test case steps with explicit expected results (#13).
- `get_launch` tool to retrieve detailed execution statistics (#12).
- Verification instructions for MCP tools (#11).

### Changed
- Mandatory confirmation and safety warnings for destructive tools (#23).
- Support for test layers by name in `update_test_case` (#15).
- Release pipeline restricted to the `main` branch (#10).
- Standardized specification cleanup (#19).

### Fixed
- Idempotent deletion messages for better feedback (#16).
- Logic for unlinking shared steps from test cases (#20).
- Exposure of the `get_launch` tool on the MCP server (#21).

## [v0.3.0] - 2026-02-03

### Added
- Launch management tools, including create and list launch operations.
- New tool entries in manifests for expanded tool coverage.
- Test layer support across test case CRUD and related tools.

### Changed
- Search test cases documentation and tests refined.
- E2E test execution supports parallel mode.

### Fixed
- Custom fields handling in test case operations.
- Test layer handling in tools and update_test_case support.
- Tag casing is preserved in search_test_cases results.

## [v0.2.2] - 2026-01-30

### Fixed
- Docker image build.

## [v0.2.1] - 2026-01-30

### Fixed
- Deployment workflows: release description now includes the changelog, and PyPI publishing steps are corrected.

## [v0.2.0] - 2026-01-30

### Added
- `get_custom_fields` tool to fetch custom fields and their allowed values (Story 3.6).
- New example payloads for the `create_test_case` tool to guide usage.
- Client generation for project and custom field controllers.
- Initial `CHANGELOG.md` and `LICENSE` documentation.

### Changed
- Default run mode changed to `stdio` for easier integration with MCP clients.
- Improved guidance for `create_test_case` tool, providing extended hints when non-existing custom fields are used (Story 3.5).
- Updated package metadata and versions.

## [v0.1.0] - 2026-01-28

### Added
- Initial release

[Unreleased]: https://github.com/ivanostanin/lucius-mcp/compare/v0.18.3...HEAD
[v0.18.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.18.2...v0.18.3
[v0.18.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.18.1...v0.18.2
[v0.18.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.18.0...v0.18.1
[v0.18.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.9...v0.18.0
[v0.17.9]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.8...v0.17.9
[v0.17.8]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.7...v0.17.8
[v0.17.7]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.6...v0.17.7
[v0.17.6]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.5...v0.17.6
[v0.17.5]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.4...v0.17.5
[v0.17.4]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.3...v0.17.4
[v0.17.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.2...v0.17.3
[v0.17.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.1...v0.17.2
[v0.17.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.17.0...v0.17.1
[v0.17.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.9...v0.17.0
[v0.16.9]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.8...v0.16.9
[v0.16.8]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.7...v0.16.8
[v0.16.7]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.6...v0.16.7
[v0.16.6]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.5...v0.16.6
[v0.16.5]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.4...v0.16.5
[v0.16.4]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.3...v0.16.4
[v0.16.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.2...v0.16.3
[v0.16.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.1...v0.16.2
[v0.16.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.16.0...v0.16.1
[v0.16.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.7...v0.16.0
[v0.15.7]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.6...v0.15.7
[v0.15.6]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.5...v0.15.6
[v0.15.5]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.4...v0.15.5
[v0.15.4]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.3...v0.15.4
[v0.15.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.2...v0.15.3
[v0.15.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.1...v0.15.2
[v0.15.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.15.0...v0.15.1
[v0.15.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.14.4...v0.15.0
[v0.14.4]: https://github.com/ivanostanin/lucius-mcp/compare/v0.14.3...v0.14.4
[v0.14.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.14.2...v0.14.3
[v0.14.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.14.1...v0.14.2
[v0.14.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.14.0...v0.14.1
[v0.14.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.13.2...v0.14.0
[v0.13.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.13.1...v0.13.2
[v0.13.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.13.0...v0.13.1
[v0.13.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.12.3...v0.13.0
[v0.12.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.12.2...v0.12.3
[v0.12.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.12.1...v0.12.2
[v0.12.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.12.0...v0.12.1
[v0.12.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.11.0...v0.12.0
[v0.11.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.6...v0.11.0
[v0.10.6]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.5...v0.10.6
[v0.10.5]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.4...v0.10.5
[v0.10.4]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.3...v0.10.4
[v0.10.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.2...v0.10.3
[v0.10.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.1...v0.10.2
[v0.10.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.10.0...v0.10.1
[v0.10.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.9.2...v0.10.0
[v0.9.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.9.1...v0.9.2
[v0.9.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.9.0...v0.9.1
[v0.9.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.8.3...v0.9.0
[v0.8.3]: https://github.com/ivanostanin/lucius-mcp/compare/v0.8.2...v0.8.3
[v0.8.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.8.1...v0.8.2
[v0.8.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.8.0...v0.8.1
[v0.8.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.7.2...v0.8.0
[v0.7.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.7.1...v0.7.2
[v0.7.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.7.0...v0.7.1
[v0.7.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.6.1...v0.7.0
[v0.6.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.6.0...v0.6.1
[v0.6.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.5.0...v0.6.0
[v0.5.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.4.1...v0.5.0
[v0.4.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.4.0...v0.4.1
[v0.4.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.3.0...v0.4.0
[v0.3.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.2.2...v0.3.0
[v0.2.2]: https://github.com/ivanostanin/lucius-mcp/compare/v0.2.1...v0.2.2
[v0.2.1]: https://github.com/ivanostanin/lucius-mcp/compare/v0.2.0...v0.2.1
[v0.2.0]: https://github.com/ivanostanin/lucius-mcp/compare/v0.1.0...v0.2.0
[v0.1.0]: https://github.com/ivanostanin/lucius-mcp/releases/tag/v0.1.0
