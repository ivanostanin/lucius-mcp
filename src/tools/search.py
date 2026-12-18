from typing import Annotated

from pydantic import Field

from src.client import AllureClient, AllureValidationError
from src.client.generated.models.shared_step_step_dto import SharedStepStepDto
from src.services.search_service import SearchQueryParser, SearchService, TestCaseDetails, TestCaseListResult
from src.tools.output_contract import DEFAULT_OUTPUT_FORMAT, OutputFormat, ToolOutput, render_output
from src.tools.output_schemas import (
    BulkTestCaseDetailsOutput,
    SearchTestCasesOutput,
    TestCaseDetailsOutput,
    output_fields,
)
from src.utils.links import shared_step_url, test_case_url

DEFAULT_STEP_DEPTH = 2


@output_fields("total", "page", "size", "total_pages", "items")
async def list_test_cases(
    page: Annotated[int, Field(description="Zero-based page index.")] = 0,
    size: Annotated[int, Field(description="Number of results per page (max 100).", le=100)] = 20,
    name_filter: Annotated[str | None, Field(description="Optional name/description search.")] = None,
    tags: Annotated[list[str] | None, Field(description="Optional tag filters (exact match).", max_length=100)] = None,
    status: Annotated[str | None, Field(description="Optional status filter (exact match).", max_length=100)] = None,
    project_id: Annotated[int | None, Field(description="Allure TestOps project ID to list test cases from.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """List all test cases in a project.

    Returns a paginated list of test cases with their IDs, names, and tags.
    Use this to review existing test documentation in a project.

    Args:
        page: Page number for pagination (0-indexed). Default: 0.
        size: Number of results per page (max 100). Default: 20.
        name_filter: Optional filter to search by name or description.
        tags: Optional list of tag names to filter by (exact match).
        status: Optional test case status name to filter by (exact match).
        project_id: Optional override for the default Project ID.
        output_format: Output format: 'json' (default) or 'plain'.

    Returns:
        A formatted list of test cases with pagination info.

    Raises:
        AuthenticationError: If no API token available from environment or arguments.
    """

    async with AllureClient.from_env(project=project_id) as client:
        service = SearchService(client=client)
        result = await service.list_test_cases(
            page=page,
            size=size,
            name_filter=name_filter,
            tags=tags,
            status=status,
        )
        base_url = client.get_base_url()
        resolved_project_id = client.get_project()

    return render_output(
        plain=_format_test_case_list(result, base_url=base_url, project_id=resolved_project_id),
        json_payload=_serialize_test_case_list_result(result, base_url=base_url, project_id=resolved_project_id),
        output_format=output_format,
    )


@output_fields("total", "page", "size", "total_pages", "items", "query", model=SearchTestCasesOutput)
async def search_test_cases(
    query: Annotated[
        str | None,
        Field(
            description=(
                "Simple search query. Examples: 'login flow', 'tag:smoke', "
                "'tag:smoke tag:regression', 'authentication tag:security'. "
                "Ignored when 'aql' is provided."
            )
        ),
    ] = None,
    aql: Annotated[
        str | None,
        Field(
            description=(
                "Raw AQL (Allure Query Language) for complex searches. "
                "Important: see https://docs.qameta.io/allure-testops/advanced/aql/ for the full AQL syntax reference."
                "Supports AND, OR, NOT operators, parentheses for grouping, and field filters. "
                "Strings must be double-quoted. Examples:\n"
                '  - \'status="failed" and tag="regression"\'\n'
                '  - \'(createdBy = "John" or createdBy = "Jane") and name ~= "test"\'\n'
                '  - \'tag in ["smoke", "e2e"] and automated = true\'\n'
                '  - \'not status = "Draft" and layer = "API"\''
            )
        ),
    ] = None,
    page: Annotated[int, Field(description="Zero-based page index.")] = 0,
    size: Annotated[int, Field(description="Number of results per page (max 100).", le=100)] = 20,
    project_id: Annotated[int | None, Field(description="Allure TestOps project ID to list test cases from.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Search for test cases by name, tag, or AQL query.

    Find test cases matching your search criteria. Supports simple name/tag search
    or advanced AQL (Allure Query Language) for complex filtering.

    Simple Query Syntax (use 'query' parameter):
    - Plain text: Searches in test case names (case-insensitive)
    - tag:value: Filters by exact tag match
    - Combined: "login tag:smoke" finds test cases with "login" in name AND "smoke" tag

    Important: see https://docs.qameta.io/allure-testops/advanced/aql/ for the full AQL syntax reference.
    AQL Syntax (use 'aql' parameter):
    - Operators: and, or, not
    - Precedence: and binds tighter than or; use parentheses to group
    - Strings are double-quoted; numbers are unquoted; booleans are true/false
    - Comparison operators: =, !=, ~= (contains), in, not in
    - Field examples: status, tag, name, createdBy, automated, layer

    Args:
        query: Simple search query. Examples:
            - "login flow" (name search)
            - "tag:smoke" (tag filter)
            - "tag:smoke tag:regression" (multiple tags - AND logic)
            - "authentication tag:security" (combined)
        aql: Raw AQL query for advanced filtering. Examples:
            - 'status="failed" and tag="regression"'
            - '(createdBy = "John" or createdBy = "Jane") and name ~= "test"'
            - 'tag in ["smoke", "e2e"] and automated = true'
            - 'id = 17'
            - 'cf["Story"] = "Story 2"'
            - 'cfv in ["Auth", "Story 2"]'
        page: Page number (0-indexed). Default: 0.
        size: Results per page (max 100). Default: 20.
        project_id: Optional override for the default Project ID.
        output_format: Output format: 'json' (default) or 'plain'.

    Returns:
        List of matching test cases or descriptive error message.

    Raises:
        AuthenticationError: If no API token available from environment or arguments.
        AllureValidationError: If AQL syntax is invalid or query is empty.

    Examples:
        search_test_cases(query="login")
        → "Found 5 test cases matching 'login':
           - [#1] User Login Flow (tags: smoke, auth)
           - [#2] Admin Login Test (tags: admin)"

        search_test_cases(aql='status="failed" and tag="regression"')
        → "Found 12 test cases matching 'status=\"failed\" and tag=\"regression\"':
           - [#5] Critical Path Test ..."
    """
    # Validate that at least one search parameter is provided
    if not aql and not query:
        raise AllureValidationError(
            "Either 'query' or 'aql' must be provided. Use 'query' for simple searches "
            "or 'aql' for advanced AQL filtering."
        )

    # Validate simple query if provided (and not using AQL)
    if not aql:
        if not isinstance(query, str) or not query.strip():
            raise AllureValidationError("Search query must be a non-empty string")

        parsed = SearchQueryParser.parse(query)
        if not parsed.name_query and not parsed.tags:
            raise AllureValidationError("Search query must include a name or tag filter")

    async with AllureClient.from_env(project=project_id) as client:
        service = SearchService(client=client)
        result = await service.search_test_cases(
            query=query,
            page=page,
            size=size,
            aql=aql,
        )
        base_url = client.get_base_url()
        resolved_project_id = client.get_project()

    # Use the appropriate display query for formatting
    display_query = aql if aql else query
    return render_output(
        plain=_format_search_results(result, display_query or "", base_url=base_url, project_id=resolved_project_id),
        json_payload={
            **_serialize_test_case_list_result(result, base_url=base_url, project_id=resolved_project_id),
            "query": display_query or "",
        },
        output_format=output_format,
    )


@output_fields(
    "id",
    "name",
    "status",
    "description",
    "precondition",
    "expected_result",
    "automated",
    "test_layer",
    "workflow",
    "links",
    "issues",
    "tags",
    "custom_fields",
    "attachments",
    "steps",
    "steps_source",
    "url",
    model=TestCaseDetailsOutput,
)
async def get_test_case_details(
    test_case_id: Annotated[int, Field(description="ID of the test case to retrieve.")],
    project_id: Annotated[int | None, Field(description="Allure TestOps project ID to list test cases from.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
    depth: Annotated[
        int,
        Field(
            ge=1,
            description=(
                "Levels of steps to return: 1 is the top level only, 2 (default) adds their nested steps, and so on. "
                "Pass a large number for every level."
            ),
        ),
    ] = DEFAULT_STEP_DEPTH,
) -> ToolOutput:
    """Get complete details of a specific test case.

    Retrieves all information about a test case including its steps, tags,
    custom fields, and attachments. A test case created from uploaded autotest
    results has no scenario of its own: its steps are then those of its latest
    test result of a closed launch, and steps_source is "last_result". For each attachment, call
    prepare_attachment_download with its attachment_id, attachment_kind, and
    test_case_id, then HTTP GET the returned Lucius URL. Use this before
    updating a test case to understand its current state.

    Args:
        test_case_id: The unique ID of the test case to retrieve.
        project_id: Optional override for the default Project ID.
        output_format: Output format: 'json' (default) or 'plain'.
        depth: Levels of steps to return, 2 by default. A step whose nested steps
            are cut off reports how many in omitted_steps; raise depth to see them.

    Returns:
        Formatted test case details including attachment preparation references.
        Call prepare_attachment_download, then HTTP GET the returned Lucius URL.

    Raises:
        AuthenticationError: If no API token available from environment or arguments.
    """
    if not isinstance(test_case_id, int) or test_case_id <= 0:
        raise AllureValidationError("Test case ID must be a positive integer")

    async with AllureClient.from_env(project=project_id) as client:
        service = SearchService(client=client)
        details = await service.get_test_case_details(test_case_id)
        base_url = client.get_base_url()
        resolved_project_id = client.get_project()

    return render_output(
        plain=_format_test_case_details(details, base_url=base_url, project_id=resolved_project_id, depth=depth),
        json_payload=_serialize_test_case_details(
            details,
            base_url=base_url,
            project_id=resolved_project_id,
            owner_test_case_id=test_case_id,
            depth=depth,
        ),
        output_format=output_format,
    )


@output_fields(
    "total",
    "succeeded",
    "failed",
    "items",
    "errors",
    "page",
    "size",
    "total_pages",
    "query",
    model=BulkTestCaseDetailsOutput,
)
async def get_bulk_test_case_details(  # noqa: C901
    test_case_ids: Annotated[
        list[int] | None,
        Field(
            description=(
                "List of test case IDs to fetch (max 100). Exactly one of test_case_ids or aql/query must be provided."
            )
        ),
    ] = None,
    aql: Annotated[
        str | None,
        Field(
            description=(
                "Raw AQL selector. Exactly one of test_case_ids or aql/query "
                "must be provided. Use with page/size for paging."
            )
        ),
    ] = None,
    query: Annotated[
        str | None,
        Field(
            description=(
                "Simple query selector (name/tag). Exactly one of test_case_ids "
                "or aql/query must be provided. Ignored when aql is provided."
            )
        ),
    ] = None,
    page: Annotated[int, Field(description="Zero-based page index for AQL selector.", ge=0)] = 0,
    size: Annotated[int, Field(description="Page size for AQL selector (max 100).", ge=1, le=100)] = 20,
    fields: Annotated[
        list[str] | None,
        Field(
            description=(
                "Projection: top-level field names to include. Defaults to minimal "
                "diff set [name, tags, precondition, expected_result, steps, "
                "custom_fields]. id is always included. Unknown names rejected."
            ),
        ),
    ] = None,
    depth: Annotated[
        int,
        Field(
            ge=1,
            description=(
                "Levels of steps to return when steps is included in fields "
                "(default 2). Ignored when steps not requested."
            ),
        ),
    ] = DEFAULT_STEP_DEPTH,
    project_id: Annotated[int | None, Field(description="Allure TestOps project ID.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Get full details for many test cases in one call.

    Accepts either an explicit list of test case IDs or an AQL/query + paging selector
    that resolves IDs via the existing search path and then fetches details concurrently.
    Exactly one selector must be supplied. Results are fetched with a bounded semaphore;
    per-item failures do not fail the whole batch (see errors array). Field projection
    keeps payload bounded; by default the minimal diff set (name, tags, precondition,
    expected_result, steps, custom_fields) is returned (id always included). Use fields
    to request only what you compare. Depth applies only when steps is included.

    Args:
        test_case_ids: List of test case IDs (max 100). Exactly one of this or aql/query.
        aql: Raw AQL filter for selector mode (e.g. 'tag="smoke"'). Exactly one selector.
        query: Simple name/tag query for selector mode. Ignored when aql is set.
        page: Zero-based page index for selector mode.
        size: Page size for selector mode (max 100).
        fields: Projection allowlist. Defaults to minimal diff set. Unknown fields rejected.
        depth: Levels of steps when steps is requested.
        project_id: Optional override for the default Project ID.
        output_format: Output format: 'json' (default) or 'plain'.

    Returns:
        Bulk envelope with successes and per-item errors, plus URLs.
    """
    async with AllureClient.from_env(project=project_id) as client:
        service = SearchService(client=client)
        result = await service.get_bulk_test_case_details(
            test_case_ids=test_case_ids,
            aql=aql,
            query=query,
            page=page,
            size=size,
            fields=fields,
            depth=depth,
        )
        base_url = client.get_base_url()
        resolved_project_id = client.get_project()

    # Serialize with projection: only requested fields (id always present)
    effective_fields = set(result.fields)
    items_payload: list[dict[str, object]] = []
    for details in result.items:
        full = _serialize_test_case_details(
            details,
            base_url=base_url,
            project_id=resolved_project_id,
            owner_test_case_id=getattr(details.test_case, "id", None)
            if isinstance(getattr(details.test_case, "id", None), int)
            else None,
            depth=depth if "steps" in effective_fields else None,
        )
        filtered = {k: v for k, v in full.items() if k in effective_fields}
        if "id" not in filtered and "id" in full:
            filtered["id"] = full["id"]
        items_payload.append(filtered)

    errors_payload = [
        {"test_case_id": e.test_case_id, "code": e.code, "message": e.message, "index": e.index} for e in result.errors
    ]

    json_payload: dict[str, object] = {
        "total": result.total,
        "succeeded": result.succeeded,
        "failed": result.failed,
        "items": items_payload,
        "errors": errors_payload,
    }
    if result.page is not None:
        json_payload["page"] = result.page
    if result.size is not None:
        json_payload["size"] = result.size
    if result.total_pages is not None:
        json_payload["total_pages"] = result.total_pages
    if result.query is not None:
        json_payload["query"] = result.query

    # Plain rendering: compact per-case summary
    plain_lines: list[str] = [f"Bulk fetched {result.succeeded} of {result.total} test cases; {result.failed} failed."]
    if result.query is not None:
        plain_lines.append(f"Selector query: {result.query} (page {result.page} size {result.size})")
    for item in result.items:
        plain_lines.append(
            _format_test_case_details(
                item,
                base_url=base_url,
                project_id=resolved_project_id,
                depth=depth if "steps" in effective_fields else None,
            )
        )
        plain_lines.append("---")
    if result.errors:
        plain_lines.append("Errors:")
        for err in result.errors:
            plain_lines.append(f"  - ID {err.test_case_id} (index {err.index}): [{err.code}] {err.message}")
    plain = "\n".join(plain_lines)

    return render_output(plain=plain, json_payload=json_payload, output_format=output_format)


def _format_test_case_list(result: TestCaseListResult, *, base_url: str = "", project_id: int = 0) -> str:
    if not result.items:
        return "No test cases found in this project."

    lines = [f"Found {result.total} test cases (page {result.page + 1} of {result.total_pages}):"]

    for tc in result.items:
        tags = ", ".join([t.name for t in (tc.tags or []) if t.name]) if tc.tags else "none"
        status = tc.status.name if tc.status and tc.status.name else "unknown"
        lines.append(f"- [#{tc.id}] {tc.name} (status: {status}; tags: {tags})")
        if base_url and isinstance(tc.id, int):
            lines.append(f"  Test Case URL: {test_case_url(base_url, project_id, tc.id)}")

    if result.page < result.total_pages - 1:
        lines.append(f"\nUse page={result.page + 1} to see more results.")

    return "\n".join(lines)


def _serialize_test_case_summary(tc: object, *, base_url: str, project_id: int) -> dict[str, object]:
    status_obj = getattr(tc, "status", None)
    status_name = getattr(status_obj, "name", None) if status_obj is not None else None

    tags_raw = getattr(tc, "tags", None)
    tags: list[str] = []
    if isinstance(tags_raw, list):
        for tag in tags_raw:
            tag_name = getattr(tag, "name", None)
            if isinstance(tag_name, str):
                tags.append(tag_name)

    test_case_id = getattr(tc, "id", None)
    payload: dict[str, object] = {
        "id": test_case_id,
        "name": getattr(tc, "name", None),
        "status": status_name or "unknown",
        "tags": tags,
    }
    if isinstance(test_case_id, int):
        payload["url"] = test_case_url(base_url, project_id, test_case_id)
    return payload


def _serialize_test_case_list_result(
    result: TestCaseListResult, *, base_url: str, project_id: int
) -> dict[str, object]:
    items = [_serialize_test_case_summary(tc, base_url=base_url, project_id=project_id) for tc in result.items]
    return {
        "total": result.total,
        "page": result.page,
        "size": result.size,
        "total_pages": result.total_pages,
        "items": items,
    }


def _format_test_case_details(
    details: TestCaseDetails, *, base_url: str = "", project_id: int = 0, depth: int | None = None
) -> str:
    tc = details.test_case
    scenario = details.scenario

    lines: list[str] = [f"**Test Case #{tc.id}: {tc.name}**"]
    if base_url and isinstance(tc.id, int):
        lines.append(f"Test Case URL: {test_case_url(base_url, project_id, tc.id)}")
    status_line = _format_status_line(tc)
    lines.append(status_line)

    if getattr(tc, "description", None):
        desc = tc.description or ""
        lines.extend(["**Description:**", desc, ""])

    if getattr(tc, "precondition", None):
        pre = tc.precondition or ""
        lines.extend(["**Preconditions:**", pre, ""])

    _exp = getattr(tc, "expected_result", None)
    if _exp is None:
        _exp = getattr(tc, "expectedResult", None)
    if _exp is not None:
        lines.extend(["**Expected result:**", str(_exp), ""])

    _append_test_layer(lines, tc)
    _append_workflow(lines, tc)
    _append_links(lines, tc)
    _append_issues(lines, tc)

    if scenario and getattr(scenario, "steps", None):
        lines.append(
            "**Steps (from the latest test result):**" if details.steps_source == "last_result" else "**Steps:**"
        )
        for i, step in enumerate(getattr(scenario, "steps", []) or [], 1):
            _format_step(step, str(i), lines, base_url=base_url, project_id=project_id, depth=depth)
        lines.append("")

    _append_tags(lines, tc)
    _append_custom_fields(lines, tc)
    _append_attachments(lines, _test_case_attachments(details))

    return "\n".join(lines)


def _serialize_test_case_details(
    details: TestCaseDetails,
    *,
    base_url: str,
    project_id: int,
    owner_test_case_id: int | None = None,
    depth: int | None = None,
) -> dict[str, object]:
    tc = details.test_case
    scenario = details.scenario

    raw_steps = getattr(scenario, "steps", []) or []
    steps = [
        _serialize_step(step, i, base_url=base_url, project_id=project_id, depth=depth)
        for i, step in enumerate(raw_steps, 1)
    ]

    custom_fields: list[dict[str, str]] = []
    for cf in getattr(tc, "custom_fields", None) or []:
        key = _get_text(getattr(cf, "custom_field", None), ["name"]) or _get_text(
            cf, ["custom_field_name", "field_name", "name"]
        )
        value = _get_text(cf, ["value", "value_text", "valueName", "value_name", "name"])
        if key and value:
            custom_fields.append({"name": key, "value": value})

    attachments: list[dict[str, object]] = []
    test_case_id = getattr(tc, "id", None)
    verified_test_case_id = (
        owner_test_case_id
        if isinstance(owner_test_case_id, int) and owner_test_case_id > 0
        else test_case_id
        if isinstance(test_case_id, int) and test_case_id > 0
        else None
    )
    for att in _test_case_attachments(details):
        name = _get_text(att, ["name", "file_name", "filename", "title"]) or "attachment"
        attachment_payload: dict[str, object] = {
            "attachment_id": _get_int(att, ["id", "attachment_id", "attachmentId"]),
            "attachment_kind": "test_case",
            "test_case_id": verified_test_case_id,
            "name": name,
            "content_type": _get_text(att, ["content_type", "contentType", "mime_type", "mimeType"]),
            "content_length": _get_int(att, ["content_length", "contentLength", "size", "length"]),
        }
        attachments.append(attachment_payload)

    status_obj = getattr(tc, "status", None)
    status_name = getattr(status_obj, "name", None) if status_obj is not None else None
    tags = [t.name for t in getattr(tc, "tags", []) or [] if getattr(t, "name", None)]

    # Case-level expected result (primary for GH-512) — "" is a valid cleared value, not None.
    expected_result = getattr(tc, "expected_result", None)
    if expected_result is None:
        expected_result = getattr(tc, "expectedResult", None)

    # Automated flag
    automated = getattr(tc, "automated", None)
    if automated is not None:
        automated = bool(automated)

    # Test layer
    test_layer = _serialize_test_layer(tc)

    # Workflow
    workflow = _serialize_workflow(tc)

    # Links
    links = _serialize_links(tc)

    # Issues (from overview, via TestCaseDtoWithCF)
    issues = _serialize_issues(tc)

    details_payload: dict[str, object] = {
        "id": test_case_id,
        "name": getattr(tc, "name", None),
        "status": status_name or "unknown",
        "description": getattr(tc, "description", None),
        "precondition": getattr(tc, "precondition", None),
        "expected_result": expected_result,
        "automated": automated,
        "test_layer": test_layer,
        "workflow": workflow,
        "links": links,
        "issues": issues,
        "tags": tags,
        "custom_fields": custom_fields,
        "attachments": attachments,
        "steps": steps,
        "steps_source": details.steps_source,
    }
    if isinstance(test_case_id, int):
        details_payload["url"] = test_case_url(base_url, project_id, test_case_id)
    return details_payload


def _format_search_results(result: TestCaseListResult, query: str, *, base_url: str = "", project_id: int = 0) -> str:
    if not result.items:
        return f"No test cases found matching '{query}'."

    lines = [f"Found {result.total} test cases matching '{query}':"]

    for tc in result.items:
        tags = ", ".join([t.name for t in (tc.tags or []) if t.name]) if tc.tags else "none"
        lines.append(f"- [#{tc.id}] {tc.name} (tags: {tags})")
        if base_url and isinstance(tc.id, int):
            lines.append(f"  Test Case URL: {test_case_url(base_url, project_id, tc.id)}")

    if result.total_pages > 1:
        lines.append(f"\nShowing page {result.page + 1} of {result.total_pages}")

    return "\n".join(lines)


def _format_status_line(tc: object) -> str:
    status_obj = getattr(tc, "status", None)
    status_name = getattr(status_obj, "name", None) if status_obj is not None else None
    status = status_name or "unknown"

    automation_raw = getattr(tc, "automation_status", None) or getattr(tc, "automated", None)
    if automation_raw is None:
        automation_text = "unknown"
    elif isinstance(automation_raw, str):
        automation_text = automation_raw
    else:
        automation_text = "Automated" if bool(automation_raw) else "Manual"

    return f"Status: {status} | Automation: {automation_text}"


def _get_text(obj: object, names: list[str]) -> str | None:
    for name in names:
        if hasattr(obj, name):
            val = getattr(obj, name)
            if val is not None:
                return str(val)
        if isinstance(obj, dict) and name in obj and obj[name] is not None:
            return str(obj[name])
    return None


def _get_int(obj: object, names: list[str]) -> int | None:
    raw = _get_text(obj, names)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _serialize_step(
    step: object, index: int, *, base_url: str = "", project_id: int = 0, depth: int | None = None
) -> dict[str, object]:
    """Serialize a step and its nested steps, down to ``depth`` levels (None: every level).

    Shared step references are handled; a step whose nested steps are cut off reports their number.
    """
    actual = _get_raw(step, ["actual_instance"]) or _get_raw(step, ["actual"])
    shared_step_ref = _get_shared_step_ref(step, actual)
    if shared_step_ref is not None:
        shared_step_id = _get_shared_step_id(shared_step_ref)
        payload: dict[str, object] = {"index": index, "type": "shared_step", "shared_step_id": shared_step_id}
        if isinstance(shared_step_id, int) and base_url:
            payload["shared_step_url"] = shared_step_url(base_url, project_id, shared_step_id)
        child_steps = _get_raw(shared_step_ref, ["steps"]) or _get_raw(step, ["steps"])
    else:
        body = (
            _get_text(actual, ["body", "description", "action"]) or _get_text(step, ["body", "description"]) or "Step"
        )
        expected = _get_text(actual, ["expected", "expected_result", "expectedResult"]) or _get_text(
            step, ["expected", "expected_result", "expectedResult"]
        )
        payload = {"index": index, "action": body}
        if expected is not None:
            payload["expected"] = expected
        child_steps = _get_raw(actual, ["steps"]) or _get_raw(step, ["steps"])

    children = child_steps if isinstance(child_steps, list) else []
    if children and _depth_reached(depth):
        payload["omitted_steps"] = len(children)
    elif children:
        payload["steps"] = [
            _serialize_step(child, i, base_url=base_url, project_id=project_id, depth=_next_depth(depth))
            for i, child in enumerate(children, 1)
        ]
    return payload


def _depth_reached(depth: int | None) -> bool:
    """Whether the step at this ``depth`` is the last level to show."""
    return depth is not None and depth <= 1


def _next_depth(depth: int | None) -> int | None:
    return None if depth is None else depth - 1


def _get_raw(obj: object, names: list[str]) -> object | None:
    for name in names:
        if hasattr(obj, name):
            val: object = getattr(obj, name)
            if val is not None:
                return val
        if isinstance(obj, dict) and name in obj:
            raw_obj: object = obj[name]
            if raw_obj is not None:
                return raw_obj
    return None


def _format_step(
    step: object, index: str, out: list[str], *, base_url: str = "", project_id: int = 0, depth: int | None = None
) -> None:
    actual = _get_raw(step, ["actual_instance"]) or _get_raw(step, ["actual"])
    shared_step_ref = _get_shared_step_ref(step, actual)

    if shared_step_ref is not None:
        shared_step_id = _get_shared_step_id(shared_step_ref)
        line = f"{index}. [Shared Step] ID: {shared_step_id}"
        if shared_step_id and isinstance(shared_step_id, int) and base_url:
            line += f" ({shared_step_url(base_url, project_id, shared_step_id)})"
        child_steps = _get_raw(shared_step_ref, ["steps"]) or _get_raw(step, ["steps"])
    else:
        body = (
            _get_text(actual, ["body", "description", "action"]) or _get_text(step, ["body", "description"]) or "Step"
        )
        expected = _get_text(actual, ["expected", "expected_result", "expectedResult"]) or _get_text(
            step, ["expected", "expected_result", "expectedResult"]
        )
        line = f"{index}. {body} → {expected}" if expected is not None else f"{index}. {body}"
        child_steps = _get_raw(actual, ["steps"]) or _get_raw(step, ["steps"])

    children = child_steps if isinstance(child_steps, list) else []
    if children and _depth_reached(depth):
        out.append(f"{line} [{len(children)} nested steps not shown, raise depth]")
        return
    out.append(line)
    for j, child in enumerate(children, 1):
        _format_step(child, f"{index}.{j}", out, base_url=base_url, project_id=project_id, depth=_next_depth(depth))


def _get_shared_step_ref(step: object, actual: object | None = None) -> object | None:
    candidate = actual if actual is not None else step
    if isinstance(candidate, SharedStepStepDto):
        return candidate

    if isinstance(candidate, dict) and ("shared_step_id" in candidate or "sharedStepId" in candidate):
        return candidate

    if actual is None and isinstance(step, SharedStepStepDto):
        return step

    return None


def _get_shared_step_id(step: object) -> object | None:
    return _get_raw(step, ["shared_step_id", "sharedStepId"])


def _append_tags(lines: list[str], tc: object) -> None:
    tags = getattr(tc, "tags", None)
    if not tags:
        return
    tag_names = [t.name for t in tags if getattr(t, "name", None)]
    if tag_names:
        lines.append(f"**Tags:** {', '.join(tag_names)}")


def _append_custom_fields(lines: list[str], tc: object) -> None:
    custom_fields = getattr(tc, "custom_fields", None)
    if not custom_fields:
        return
    formatted = []
    for cf in custom_fields:
        key = _get_text(getattr(cf, "custom_field", None), ["name"]) or _get_text(
            cf, ["custom_field_name", "field_name", "name"]
        )
        value = _get_text(cf, ["value", "value_text", "valueName", "value_name", "name"])
        if key and value:
            formatted.append(f"{key}={value}")
    if formatted:
        lines.append(f"**Custom Fields:** {', '.join(formatted)}")


def _append_attachments(lines: list[str], attachments: list[object]) -> None:
    if not attachments:
        return

    parts: list[str] = []
    for att in attachments:
        name = _get_text(att, ["name", "file_name", "filename", "title"]) or "attachment"
        att_id = _get_text(att, ["id", "attachment_id", "attachmentId"])
        content_type = _get_text(att, ["content_type", "contentType", "mime_type", "mimeType"])
        content_length = _get_int(att, ["content_length", "contentLength", "size", "length"])
        metadata: list[str] = []
        if att_id:
            metadata.append(f"id: {att_id}")
        if content_type:
            metadata.append(f"content type: {content_type}")
        if content_length is not None:
            metadata.append(f"content length: {content_length}")
        parts.append(f"{name} ({'; '.join(metadata)})" if metadata else name)

    if parts:
        lines.append("**Attachments:** " + ", ".join(parts))


def _append_test_layer(lines: list[str], tc: object) -> None:
    tl = getattr(tc, "test_layer", None) or getattr(tc, "testLayer", None)
    if tl is None:
        return
    tl_id = getattr(tl, "id", None)
    tl_name = getattr(tl, "name", None)
    if tl_name or tl_id is not None:
        label = tl_name or f"#{tl_id}"
        if tl_id is not None and tl_name:
            label = f"{tl_name} (#{tl_id})"
        lines.append(f"**Test layer:** {label}")


def _append_workflow(lines: list[str], tc: object) -> None:
    wf = getattr(tc, "workflow", None)
    if wf is None:
        return
    wf_id = getattr(wf, "id", None)
    wf_name = getattr(wf, "name", None)
    if wf_name or wf_id is not None:
        label = wf_name or f"#{wf_id}"
        if wf_id is not None and wf_name:
            label = f"{wf_name} (#{wf_id})"
        lines.append(f"**Workflow:** {label}")


def _append_links(lines: list[str], tc: object) -> None:
    links = getattr(tc, "links", None)
    if not links:
        return
    parts: list[str] = []
    for link in links:
        name = _get_text(link, ["name"]) or "link"
        url = _get_text(link, ["url"]) or ""
        type_ = _get_text(link, ["type"])
        if url:
            entry = f"{name}: {url}"
            if type_:
                entry += f" (type: {type_})"
            parts.append(entry)
        elif name:
            parts.append(name)
    if parts:
        lines.append(f"**Links:** {', '.join(parts)}")


def _append_issues(lines: list[str], tc: object) -> None:
    issues = getattr(tc, "issues", None)
    if not issues:
        return
    parts: list[str] = []
    for issue in issues:
        key = _get_text(issue, ["key", "issue_key", "name"]) or _get_text(issue, ["id"]) or ""
        name = _get_text(issue, ["name"]) or ""
        url = _get_text(issue, ["url"])
        if key and name and key != name:
            entry = f"{key} ({name})"
        elif key:
            entry = key
        elif name:
            entry = name
        else:
            continue
        if url:
            entry += f" [{url}]"
        parts.append(entry)
    if parts:
        lines.append(f"**Linked issues:** {', '.join(parts)}")


def _serialize_test_layer(tc: object) -> dict[str, object] | None:
    tl = getattr(tc, "test_layer", None) or getattr(tc, "testLayer", None)
    if tl is None:
        return None
    tl_id = getattr(tl, "id", None)
    tl_name = getattr(tl, "name", None)
    if tl_id is None and tl_name is None:
        return None
    payload: dict[str, object] = {}
    if tl_id is not None:
        payload["id"] = tl_id
    if tl_name is not None:
        payload["name"] = tl_name
    return payload


def _serialize_workflow(tc: object) -> dict[str, object] | None:
    wf = getattr(tc, "workflow", None)
    if wf is None:
        return None
    wf_id = getattr(wf, "id", None)
    wf_name = getattr(wf, "name", None)
    if wf_id is None and wf_name is None:
        return None
    payload: dict[str, object] = {}
    if wf_id is not None:
        payload["id"] = wf_id
    if wf_name is not None:
        payload["name"] = wf_name
    return payload


def _serialize_links(tc: object) -> list[dict[str, object]] | None:
    links = getattr(tc, "links", None)
    if not links:
        return None
    result: list[dict[str, object]] = []
    for link in links:
        name = _get_text(link, ["name"])
        url = _get_text(link, ["url"])
        type_ = _get_text(link, ["type"])
        if not url:
            continue
        entry: dict[str, object] = {"name": name or "link", "url": url}
        if type_:
            entry["type"] = type_
        result.append(entry)
    return result if result else None


def _serialize_issues(tc: object) -> list[dict[str, object]] | None:
    issues = getattr(tc, "issues", None)
    if not issues:
        return None
    result: list[dict[str, object]] = []
    for issue in issues:
        key = _get_text(issue, ["key", "issue_key"])
        name = _get_text(issue, ["name"])
        url = _get_text(issue, ["url"])
        id_ = _get_int(issue, ["id", "issue_id", "issueId"])
        type_ = _get_text(issue, ["type"])
        if not key and not name and id_ is None:
            continue
        entry: dict[str, object] = {}
        if id_ is not None:
            entry["id"] = id_
        if key:
            entry["key"] = key
        if name:
            entry["name"] = name
        if url:
            entry["url"] = url
        if type_:
            entry["type"] = type_
        result.append(entry)
    return result if result else None


def _test_case_attachments(details: TestCaseDetails) -> list[object]:
    """Return every deduplicated test-case attachment available to the caller."""

    scenario = details.scenario
    direct_attachments = list(getattr(scenario, "attachments", None) or []) if scenario else []
    listed_attachments = list(details.attachments)

    attachments: list[object] = []
    seen_ids: set[int] = set()
    for attachment in [*direct_attachments, *listed_attachments]:
        attachment_id = _get_int(attachment, ["id", "attachment_id", "attachmentId"])
        if attachment_id is not None:
            if attachment_id in seen_ids:
                continue
            seen_ids.add(attachment_id)
        attachments.append(attachment)
    return attachments
