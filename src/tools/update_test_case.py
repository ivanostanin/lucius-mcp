from typing import Annotated

from pydantic import Field

from src.client import AllureClient
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from src.tools.output_contract import DEFAULT_OUTPUT_FORMAT, OutputFormat, ToolOutput, render_output
from src.tools.output_schemas import output_fields
from src.utils.links import test_case_url


@output_fields("requires_confirmation", "action", "test_case_id", "id", "name", "summary", "changes", "url")
async def update_test_case(
    test_case_id: Annotated[int, Field(description="The ID of the test case to update")],
    name: Annotated[str | None, Field(description="New name for the test case")] = None,
    description: Annotated[str | None, Field(description="New description")] = None,
    precondition: Annotated[str | None, Field(description="New precondition")] = None,
    steps: Annotated[
        list[dict[str, object]] | None,
        Field(
            description=(
                "New list of steps. Each step is a dict with 'action', 'expected', and optional 'attachments' list."
            )
        ),
    ] = None,
    tags: Annotated[list[str] | None, Field(description="New list of tags")] = None,
    attachments: Annotated[
        list[dict[str, str]] | None,
        Field(description="New list of global attachments. Each dict has 'name' and 'content' (base64) or 'url'."),
    ] = None,
    custom_fields: Annotated[
        dict[str, str | list[str]] | None,
        Field(description="Dictionary of custom fields to update (Name -> Value or list of values)"),
    ] = None,
    allow_new_values: Annotated[
        bool | None,
        Field(
            description="If True, allow custom field values not in the field's allowed list. "
            "By default unknown values are refused. Use this to create new values on-the-fly."
        ),
    ] = None,
    automated: Annotated[bool | None, Field(description="Set whether the test case is automated")] = None,
    expected_result: Annotated[str | None, Field(description="Global expected result for the test case")] = None,
    status_id: Annotated[int | None, Field(description="ID of the test case status")] = None,
    test_layer_id: Annotated[int | None, Field(description="ID of the test layer")] = None,
    test_layer_name: Annotated[str | None, Field(description="Name of the test layer")] = None,
    workflow_id: Annotated[int | None, Field(description="ID of the workflow")] = None,
    links: Annotated[
        list[dict[str, str]] | None,
        Field(description="New list of external links. Each dict has 'name', 'url', and optional 'type'."),
    ] = None,
    # Issue Linking
    issues: Annotated[
        list[str] | None,
        Field(description="List of issue keys to ADD (e.g. ['PROJ-123'])."),
    ] = None,
    remove_issues: Annotated[
        list[str] | None,
        Field(description="List of issue keys to REMOVE."),
    ] = None,
    clear_issues: Annotated[
        bool | None,
        Field(description="If True, remove ALL issues from the test case."),
    ] = None,
    integration_id: Annotated[
        int | None,
        Field(
            description=(
                "Optional integration ID for issue linking (use list_integrations to find IDs). "
                "Required when multiple integrations exist and adding issues. Mutually exclusive with integration_name."
            )
        ),
    ] = None,
    integration_name: Annotated[
        str | None,
        Field(
            description=(
                "Optional integration name for issue linking (exact case-sensitive match). "
                "Required when multiple integrations exist and adding issues. Mutually exclusive with integration_id."
            )
        ),
    ] = None,
    project_id: Annotated[int | None, Field(description="Optional override for the default Project ID.")] = None,
    confirm: Annotated[bool, Field(description="Must be set to True to proceed with update. Safety measure.")] = False,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Update an existing test case in Allure TestOps.
    ⚠️ CAUTION: Destructive.

    Performs a partial update: only supplied fields are sent to the API. When
    provided, ``steps`` replace all existing steps, and ``attachments`` replace
    all existing global attachments. Omit a field to preserve its current value.

    Args:
        test_case_id: The ID of the test case to update.
        name: New name for the test case.
        description: New description for the test case.
        precondition: New precondition text.
        steps: New list of steps. Each step is a dict with ``action``,
            ``expected``, and optional ``attachments`` list.
        tags: New list of tags.
        attachments: New list of global attachments. Each dict has ``name`` and
            either ``content`` (base64) or ``url``.
        custom_fields: Custom field updates as a name-to-value (or list of values) mapping.
        allow_new_values: If True, allow values not in allowed list.
        automated: Whether the test case is automated.
        expected_result: Global expected result for the test case.
        status_id: ID of the test case status.
        test_layer_id: ID of the test layer.
        test_layer_name: Name of the test layer.
        workflow_id: ID of the workflow.
        links: New list of external links. Each dict has ``name``, ``url``,
            and optional ``type``.
        issues: List of issue keys to ADD (e.g. ['PROJ-123']).
        remove_issues: List of issue keys to REMOVE.
        clear_issues: If True, remove ALL issues from the test case.
        integration_id: Optional integration ID for issue linking.
        integration_name: Optional integration name for issue linking.
        project_id: Optional override for the default Project ID.
        confirm: Must be set to True to proceed with update.
            This is a safety measure to prevent accidental updates.
        output_format: Output format: 'json' (default) or 'plain'.

    Returns:
        A confirmation message summarizing the update.

    Raises:
        AuthenticationError: If no API token available from environment or
            arguments.
    """
    if not confirm:
        message = (
            "⚠️ Update requires confirmation.\n\n"
            "This will modify test case properties and may overwrite existing data. "
            f"Please call again with confirm=True to proceed with updating test case {test_case_id}."
        )
        return render_output(
            plain=message,
            json_payload={
                "requires_confirmation": True,
                "test_case_id": test_case_id,
                "action": "update_test_case",
            },
            output_format=output_format,
        )

    async with AllureClient.from_env(project=project_id) as client:
        service = TestCaseService(client=client)
        url = test_case_url(client.get_base_url(), client.get_project(), test_case_id)
        update_data = TestCaseUpdate(
            name=name,
            description=description,
            precondition=precondition,
            steps=steps,
            tags=tags,
            attachments=attachments,
            custom_fields=custom_fields,
            allow_new_values=allow_new_values,
            automated=automated,
            expected_result=expected_result,
            status_id=status_id,
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
            workflow_id=workflow_id,
            links=links,
            issues=issues,
            remove_issues=remove_issues,
            clear_issues=clear_issues,
            integration_id=integration_id,
            integration_name=integration_name,
        )

        update_result = await service.update_test_case_with_changes(test_case_id, update_data)
        updated_case = update_result.test_case
        changes = update_result.changes

        summary = ", ".join(changes) if changes else "No changes made (idempotent)"
        message = f"Test Case {updated_case.id} updated successfully. Changes: {summary}\nTest Case URL: {url}"
        return render_output(
            plain=message,
            json_payload={
                "id": updated_case.id,
                "name": getattr(updated_case, "name", None),
                "summary": summary,
                "changes": changes,
                "url": url,
            },
            output_format=output_format,
        )
