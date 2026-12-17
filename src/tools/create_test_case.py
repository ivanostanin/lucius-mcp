"""Tool for creating Test Cases in Allure TestOps."""

from typing import Annotated

from pydantic import Field

from src.client import AllureClient
from src.services.test_case_service import TestCaseService
from src.tools.output_contract import DEFAULT_OUTPUT_FORMAT, OutputFormat, ToolOutput, render_output
from src.tools.output_schemas import output_fields
from src.utils.links import test_case_url


@output_fields("id", "name", "issues", "url")
async def create_test_case(
    name: Annotated[str, Field(description="The name of the test case.")],
    description: Annotated[str | None, Field(description="A markdown description of the test case.")] = None,
    steps: Annotated[
        list[dict[str, object]] | None,
        Field(
            description="List of steps. Each step must be a dict with 'action' and 'expected' keys. "
            "Example: [{'action': 'Login', 'expected': 'Dashboard visible'}]"
        ),
    ] = None,
    tags: Annotated[list[str] | None, Field(description="List of tag names.")] = None,
    attachments: Annotated[
        list[dict[str, str]] | None,
        Field(
            description="List of attachments."
            "Example Base64: [{'name': 's.png', 'content': '<base64>', 'content_type': 'image/png'}]"
            "Example URL: [{'name': 'report.pdf', 'url': 'http://example.com/report.pdf', "
            "'content_type': 'application/pdf'}]"
        ),
    ] = None,
    custom_fields: Annotated[
        dict[str, str | list[str]] | None,
        Field(
            description="Dictionary of custom field names and their values (string or list of strings)."
            "Example: {'Layer': 'UI', 'Components': ['Auth', 'DB']}"
        ),
    ] = None,
    allow_new_values: Annotated[
        bool,
        Field(
            description="If True, allow custom field values not in the field's allowed list. "
            "By default unknown values are refused. Use this to create new values on-the-fly "
            "or use create_custom_field_value first."
        ),
    ] = False,
    test_layer_id: Annotated[
        int | None,
        Field(
            description=(
                "Optional test layer ID to assign (use list_test_layers to find IDs). "
                "If provided, the layer must exist in the project."
            )
        ),
    ] = None,
    test_layer_name: Annotated[
        str | None,
        Field(
            description=(
                "Optional test layer name to assign (exact case-sensitive match). "
                "Mutually exclusive with test_layer_id."
            )
        ),
    ] = None,
    issues: Annotated[
        list[str] | None,
        Field(description="Optional list of issue keys to link (e.g., ['PROJ-123'])."),
    ] = None,
    integration_id: Annotated[
        int | None,
        Field(
            description=(
                "Optional integration ID for issue linking (use list_integrations to find IDs). "
                "Required when multiple integrations exist. Mutually exclusive with integration_name."
            )
        ),
    ] = None,
    integration_name: Annotated[
        str | None,
        Field(
            description=(
                "Optional integration name for issue linking (exact case-sensitive match). "
                "Required when multiple integrations exist. Mutually exclusive with integration_id."
            )
        ),
    ] = None,
    precondition: Annotated[
        str | None,
        Field(description="Optional precondition text for the test case."),
    ] = None,
    expected_result: Annotated[
        str | None,
        Field(description="Optional expected result for the test case."),
    ] = None,
    links: Annotated[
        list[dict[str, str]] | None,
        Field(description="Optional list of external links. Each dict has 'name', 'url', and optional 'type'."),
    ] = None,
    project_id: Annotated[int | None, Field(description="Optional override for the default Project ID.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Create a new test case in Allure TestOps.

    Args:
        name: The name of the test case.
        description: A markdown description of the test case.
        steps: List of steps. Each step must be a dict with 'action' and 'expected' keys.
               Example: [{'action': 'Login', 'expected': 'Dashboard visible'}]
        tags: List of tag names.
        attachments: List of attachments.
                     Example Base64: [{'name': 's.png', 'content': '<base64>', 'content_type': 'image/png'}]
                     Example URL: [{'name': 'report.pdf', 'url': 'http://example.com/report.pdf',
                                    'content_type': 'application/pdf'}]
        custom_fields: Dictionary of custom field names and their values (string or list of strings).
                       Example: {'Layer': 'UI', 'Components': ['Auth', 'DB']}
        allow_new_values: If True, allow custom field values not in allowed list.
        test_layer_id: Optional test layer ID to assign (use list_test_layers to find IDs).
        test_layer_name: Optional test layer name to assign (exact case-sensitive match).
        issues: Optional list of issue keys to link (e.g., ['PROJ-123']).
        integration_id: Optional integration ID for issue linking (required when multiple integrations exist).
        integration_name: Optional integration name for issue linking (mutually exclusive with integration_id).
        precondition: Optional precondition text for the test case.
        expected_result: Optional expected result for the test case.
        links: Optional list of external links. Each dict has ``name``, ``url``, and optional ``type``.
        project_id: Optional override for the default Project ID.
        output_format: Output format: 'json' (default) or 'plain'.

    Returns:
        A message confirming creation with the ID and Name.

    Raises:
        AuthenticationError: If no API token available from environment or arguments.
    """

    async with AllureClient.from_env(project=project_id) as client:
        service = TestCaseService(client=client)
        result = await service.create_test_case(
            name=name,
            description=description,
            steps=steps,
            tags=tags,
            attachments=attachments,
            custom_fields=custom_fields,
            allow_new_values=allow_new_values,
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
            issues=issues,
            integration_id=integration_id,
            integration_name=integration_name,
            precondition=precondition,
            expected_result=expected_result,
            links=links,
        )
        if result.id is None:
            raise ValueError("Created test case is missing an ID")
        url = test_case_url(client.get_base_url(), client.get_project(), result.id)
        msg = f"Created Test Case ID: {result.id} Name: {result.name}"
        if issues:
            msg += f" with {len(issues)} linked issues: {', '.join(issues)}"
        msg += f"\nTest Case URL: {url}"
        payload = {
            "id": result.id,
            "name": result.name,
            "issues": issues or [],
            "url": url,
        }
        return render_output(plain=msg, json_payload=payload, output_format=output_format)
