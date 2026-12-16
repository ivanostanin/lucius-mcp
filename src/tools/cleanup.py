"""Cleanup tools for permanently removing archived entities."""

from typing import Annotated

from pydantic import Field

from src.client import AllureClient
from src.services.custom_field_service import CustomFieldService
from src.services.shared_step_service import SharedStepService
from src.services.test_case_service import TestCaseService
from src.tools.output_contract import (
    DEFAULT_OUTPUT_FORMAT,
    OutputFormat,
    ToolOutput,
    render_confirmation_required,
    render_output,
)
from src.tools.output_schemas import output_fields

DESTRUCTIVE_CONFIRMATION_MESSAGE = "⚠️ Destructive operation. Pass confirm=True to proceed."


@output_fields("requires_confirmation", "action", "deleted_count", "would_delete_count", "test_case_ids", "dry_run")
async def delete_archived_test_cases(
    confirm: Annotated[bool, Field(description="Must be set to True to proceed.")] = False,
    test_case_ids: Annotated[
        list[int] | None,
        Field(description="Optional IDs to permanently delete. Omit to target all archived test cases in the project."),
    ] = None,
    project_id: Annotated[int | None, Field(description="Optional Allure TestOps project ID override.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Preview or permanently delete archived/deleted test cases in the current project.

    Args:
        confirm: Must be set to True to permanently delete the selected archived cases.
        test_case_ids: Optional IDs to delete. Omit to select all archived cases in the project.
        project_id: Optional Allure TestOps project ID override.
        output_format: Output format: 'json' (default) or 'plain'.
    """
    async with AllureClient.from_env(project=project_id) as client:
        service = TestCaseService(client=client)
        if not confirm:
            archived_ids = await service.list_archived_ids(test_case_ids=test_case_ids)
            return render_output(
                plain=(
                    f"Preview: {len(archived_ids)} archived test case(s) would be deleted: {archived_ids}. "
                    "Pass confirm=True to proceed."
                ),
                json_payload={
                    "dry_run": True,
                    "deleted_count": 0,
                    "would_delete_count": len(archived_ids),
                    "test_case_ids": archived_ids,
                    "requires_confirmation": True,
                    "action": "delete_archived_test_cases",
                },
                output_format=output_format,
            )
        archived_ids = await service.list_archived_ids(test_case_ids=test_case_ids)
        deleted_count = await service.cleanup_archived(test_case_ids=archived_ids)
        return render_output(
            plain=f"Deleted {deleted_count} archived test case(s).",
            json_payload={
                "dry_run": False,
                "deleted_count": deleted_count,
                "would_delete_count": 0,
                "test_case_ids": archived_ids,
                "requires_confirmation": False,
                "action": "delete_archived_test_cases",
            },
            output_format=output_format,
        )


@output_fields("requires_confirmation", "action", "deleted_count", "would_delete_count", "shared_step_ids", "dry_run")
async def delete_archived_shared_steps(
    confirm: Annotated[bool, Field(description="Must be set to True to proceed.")] = False,
    shared_step_ids: Annotated[
        list[int] | None,
        Field(
            description="Optional IDs to permanently delete. Omit to target all archived shared steps in the project."
        ),
    ] = None,
    project_id: Annotated[int | None, Field(description="Optional Allure TestOps project ID override.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Preview or permanently delete archived shared steps in the current project.

    Args:
        confirm: Must be set to True to permanently delete the selected archived shared steps.
        shared_step_ids: Optional IDs to delete. Omit to select all archived shared steps in the project.
        project_id: Optional Allure TestOps project ID override.
        output_format: Output format: 'json' (default) or 'plain'.
    """
    async with AllureClient.from_env(project=project_id) as client:
        service = SharedStepService(client=client)
        if not confirm:
            archived_ids = await service.list_archived_ids(shared_step_ids=shared_step_ids)
            return render_output(
                plain=(
                    f"Preview: {len(archived_ids)} archived shared step(s) would be deleted: {archived_ids}. "
                    "Pass confirm=True to proceed."
                ),
                json_payload={
                    "dry_run": True,
                    "deleted_count": 0,
                    "would_delete_count": len(archived_ids),
                    "shared_step_ids": archived_ids,
                    "requires_confirmation": True,
                    "action": "delete_archived_shared_steps",
                },
                output_format=output_format,
            )
        archived_ids = await service.list_archived_ids(shared_step_ids=shared_step_ids)
        deleted_count = await service.cleanup_archived(shared_step_ids=archived_ids)
        return render_output(
            plain=f"Deleted {deleted_count} archived shared step(s).",
            json_payload={
                "dry_run": False,
                "deleted_count": deleted_count,
                "would_delete_count": 0,
                "shared_step_ids": archived_ids,
                "requires_confirmation": False,
                "action": "delete_archived_shared_steps",
            },
            output_format=output_format,
        )


@output_fields("requires_confirmation", "action", "deleted_count")
async def delete_unused_custom_fields(
    confirm: Annotated[bool, Field(description="Must be set to True to proceed.")] = False,
    project_id: Annotated[int | None, Field(description="Optional Allure TestOps project ID override.")] = None,
    output_format: Annotated[OutputFormat | None, Field(description="Output format: 'json' (default) or 'plain'.")] = (
        DEFAULT_OUTPUT_FORMAT
    ),
) -> ToolOutput:
    """Delete custom fields that are unused by any test case in the current project.

    Args:
        confirm: Must be set to True to proceed.
        project_id: Optional Allure TestOps project ID override.
        output_format: Output format: 'json' (default) or 'plain'.
    """
    if not confirm:
        return render_confirmation_required(
            action="delete_unused_custom_fields",
            plain=DESTRUCTIVE_CONFIRMATION_MESSAGE,
            output_format=output_format,
        )

    async with AllureClient.from_env(project=project_id) as client:
        service = CustomFieldService(client=client)
        deleted_count = await service.cleanup_unused()
        return render_output(
            plain=f"Deleted {deleted_count} unused custom field(s).",
            json_payload={"deleted_count": deleted_count},
            output_format=output_format,
        )
