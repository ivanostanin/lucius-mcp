"""Thin tool wrapper for upsert_test_case — delegates all logic to TestCaseService."""

from typing import Annotated, Literal

from pydantic import Field

from src.client import AllureClient
from src.services.test_case_service import TestCaseService
from src.tools.output_contract import DEFAULT_OUTPUT_FORMAT, OutputFormat, ToolOutput, render_output
from src.tools.output_schemas import UpsertTestCaseOutput, output_fields
from src.utils.links import test_case_url


def _format_upsert_result(  # noqa: C901
    _result: object,
    *,
    base_url: str = "",
    project_id: int = 0,
) -> str:
    """Human-readable summary for the upsert operation."""
    action = getattr(_result, "action", "unknown")
    test_case_id = getattr(_result, "id", None)
    ids = getattr(_result, "ids", None)
    changed_fields: list[str] = getattr(_result, "changed_fields", []) or []
    name = getattr(_result, "name", None)

    if action == "conflict":
        id_list = ", ".join(str(i) for i in (ids or []))
        line = f"Conflict: external key matches {len(ids or [])} test cases: {id_list}. No write performed."
        if base_url and ids:
            for cid in ids or []:
                if isinstance(cid, int):
                    line += f"\n  Conflicting case: {test_case_url(base_url, project_id, cid)}"
        return line

    if action == "skipped_possible_duplicate":
        id_list = ", ".join(str(i) for i in (ids or []))
        line = f"Skipped: possible duplicate(s) found without the external key: {id_list}. No write performed."
        if base_url and ids:
            for cid in ids or []:
                if isinstance(cid, int):
                    line += f"\n  Candidate: {test_case_url(base_url, project_id, cid)}"
        return line

    if action == "created":
        line = f"Created Test Case {test_case_id}"
        if name:
            line += f": '{name}'"
        if changed_fields:
            line += f" (fields written: {', '.join(changed_fields)})"
        if base_url and isinstance(test_case_id, int):
            line += f"\nTest Case URL: {test_case_url(base_url, project_id, test_case_id)}"
        return line

    if action == "updated":
        line = f"Test Case {test_case_id} updated"
        if name:
            line += f": '{name}'"
        if changed_fields:
            line += f" (changed: {', '.join(changed_fields)})"
        else:
            line += " (no fields changed)"
        if base_url and isinstance(test_case_id, int):
            line += f"\nTest Case URL: {test_case_url(base_url, project_id, test_case_id)}"
        return line

    if action == "unchanged":
        line = f"Test Case {test_case_id} already up to date — no write performed"
        if name:
            line += f": '{name}'"
        if base_url and isinstance(test_case_id, int):
            line += f"\nTest Case URL: {test_case_url(base_url, project_id, test_case_id)}"
        return line

    # Preview variants would be would_create / would_update but spec says same vocabulary
    return f"Upsert result: action={action}, id={test_case_id}, changed_fields={changed_fields}"


@output_fields(
    "action",
    "id",
    "ids",
    "changed_fields",
    "name",
    "url",
    "requires_confirmation",
    model=UpsertTestCaseOutput,
)
async def upsert_test_case(
    key: Annotated[
        dict[str, str],
        Field(
            description=(
                "External key to match on — exactly one form required. "
                'Tag: {"tag": "TC-LOGIN-01"} or '
                'Custom field: {"custom_field": "External ID", "value": "EXT-123"}'
            )
        ),
    ],
    name: Annotated[str | None, Field(description="Desired test case name.")] = None,
    description: Annotated[str | None, Field(description="Desired description.")] = None,
    precondition: Annotated[str | None, Field(description="Desired precondition.")] = None,
    expected_result: Annotated[str | None, Field(description="Desired expected result.")] = None,
    steps: Annotated[
        list[dict[str, object]] | None,
        Field(
            description=(
                "Desired steps. Each step: {'action': '...', 'expected': '...', optional 'attachments', 'steps'}. "
                "Omit to preserve existing steps; pass [] to clear all steps."
            )
        ),
    ] = None,
    tags: Annotated[
        list[str] | None,
        Field(
            description=(
                "Desired tags. Omit to preserve; pass [] to clear all tags. "
                "Must include the external tag when matching by tag."
            )
        ),
    ] = None,
    custom_fields: Annotated[
        dict[str, str | list[str]] | None,
        Field(
            description=(
                "Desired custom field values (Name -> Value(s)). "
                "Omit to preserve; empty handling: key mapped to '' or '[]' clears that field."
            )
        ),
    ] = None,
    allow_new_values: Annotated[
        bool | None,
        Field(
            description=(
                "If True, allow custom field values not in the allowed list. By default unknown values are refused."
            )
        ),
    ] = None,
    test_layer_id: Annotated[
        int | None,
        Field(description="Desired test layer ID (use list_test_layers to find IDs)."),
    ] = None,
    test_layer_name: Annotated[
        str | None,
        Field(
            description="Desired test layer name (exact case-sensitive match). Mutually exclusive with test_layer_id."
        ),
    ] = None,
    status_id: Annotated[int | None, Field(description="Desired status ID.")] = None,
    workflow_id: Annotated[int | None, Field(description="Desired workflow ID.")] = None,
    links: Annotated[
        list[dict[str, str]] | None,
        Field(description="Desired external links. Each dict has 'name', 'url', optional 'type'. Omit to preserve."),
    ] = None,
    issues: Annotated[
        list[str] | None,
        Field(description="Issue keys to link (e.g. ['PROJ-123']). Append-only; omit to leave issue links unchanged."),
    ] = None,
    integration_id: Annotated[
        int | None,
        Field(description="Optional integration ID for issue linking."),
    ] = None,
    integration_name: Annotated[
        str | None,
        Field(description="Optional integration name for issue linking."),
    ] = None,
    attachments: Annotated[
        list[dict[str, str]] | None,
        Field(description="Attachments for the test case."),
    ] = None,
    automated: Annotated[bool | None, Field(description="Whether the test case is automated.")] = None,
    on_possible_duplicate: Annotated[
        Literal["skip", "create"],
        Field(
            description=(
                "When 0 key matches but a name-similar case without the key exists (possible duplicate), "
                "'skip' (default) refuses with skipped_possible_duplicate, 'create' creates anyway."
            )
        ),
    ] = "skip",
    confirm: Annotated[
        bool,
        Field(
            description=(
                "Must be True to execute the write (create or update). "
                "When False (default) this is a preview/dry-run: no writes are performed, "
                "the action indicates what would happen, with changed_fields and id/ids."
            )
        ),
    ] = False,
    project_id: Annotated[int | None, Field(description="Optional override for the default Project ID.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Idempotent upsert of a test case by external key (tag or custom field).

    Exactly one key form is required: {tag} OR {custom_field + value}. The tool searches
    for cases carrying that key and behaves as:

    - 0 matches → create with the supplied fields (or report skipped_possible_duplicate
      when a name-similar case without the key exists and on_possible_duplicate=skip).
    - 1 match → minimal-diff update: only fields whose normalized values differ are written;
      steps are replaced only when their signatures differ; omitted/null fields are preserved.
    - >1 matches → conflict with ids, never writes.

    Field-omission rule: omit a field or pass null to leave it alone (preserved, not compared);
    pass "" or [] to explicitly clear it (compared, and patched if different). This applies to
    both the create and update paths so hand-edits in description/precondition/steps are safe.

    By default this is a preview (confirm=false): no writes, returns action/id/changed_fields.
    Set confirm=true to execute the write.

    Args:
        key: External key — {"tag": "TC-XXX"} or {"custom_field": "External ID", "value": "..."}.
        name: Desired name.
        description: Desired description.
        precondition: Desired precondition.
        expected_result: Desired expected result.
        steps: Desired steps.
        tags: Desired tags.
        custom_fields: Desired custom field values.
        allow_new_values: If True, allow values not in allowed list.
        test_layer_id: Desired test layer ID.
        test_layer_name: Desired test layer name.
        status_id: Desired status ID.
        workflow_id: Desired workflow ID.
        links: Desired external links.
        issues: Issue keys to link.
        integration_id: Integration ID for issue links.
        integration_name: Integration name for issue links.
        attachments: Attachments.
        automated: Whether automated.
        on_possible_duplicate: How to handle name-similar case without key ("skip" or "create").
        confirm: Must be True to write. Default False = preview.
        project_id: Optional override for default project.
        output_format: Output format.

    Returns:
        Structured upsert result with action, id/ids, changed_fields, name, url.
    """
    async with AllureClient.from_env(project=project_id) as client:
        service = TestCaseService(client=client)
        base_url = client.get_base_url()
        resolved_project_id = client.get_project()

        result = await service.upsert_test_case(
            key=key,
            name=name,
            description=description,
            precondition=precondition,
            expected_result=expected_result,
            steps=steps,
            tags=tags,
            custom_fields=custom_fields,
            allow_new_values=allow_new_values,
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
            status_id=status_id,
            workflow_id=workflow_id,
            links=links,
            issues=issues,
            integration_id=integration_id,
            integration_name=integration_name,
            attachments=attachments,
            automated=automated,
            on_possible_duplicate=on_possible_duplicate,
            confirm=confirm,
        )

        # Plain text
        plain = _format_upsert_result(result, base_url=base_url, project_id=resolved_project_id)

        # Dry-run hint
        if not confirm and result.action not in (
            "conflict",
            "skipped_possible_duplicate",
            "unchanged",
        ):
            plain += (
                "\n\n(Preview — confirm=true was not set, so no write was "
                "performed. Call again with confirm=true to apply.)"
            )

        # JSON payload
        payload: dict[str, object | None] = {
            "action": result.action,
            "id": result.id,
            "ids": result.ids,
            "changed_fields": result.changed_fields,
            "name": result.name,
            "url": result.url,
        }

        return render_output(plain=plain, json_payload=payload, output_format=output_format)
