import difflib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from pydantic import ValidationError as PydanticValidationError

from src.client import (
    AllureClient,
    AttachmentStepDtoWithName,
    StepWithExpected,
    TestCaseDtoWithCF,
)
from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError, TestCaseNotFoundError
from src.client.generated.exceptions import ApiException
from src.client.generated.models import (
    CustomFieldDto,
    CustomFieldValueDto,
    CustomFieldValueWithCfDto,
    ExternalLinkDto,
    IssueDto,
    ScenarioStepCreateDto,
    SharedStepScenarioDtoStepsInner,
    TestCaseBulkIssueDto,
    TestCaseCreateV2Dto,
    TestCaseDto,
    TestCaseOverviewDto,
    TestCaseTreeSelectionDto,
    TestLayerDto,
    TestTagDto,
)
from src.client.generated.models.attachment_step_dto import AttachmentStepDto
from src.client.generated.models.body_step_dto import BodyStepDto
from src.client.generated.models.expected_body_step_dto import ExpectedBodyStepDto
from src.client.generated.models.shared_step_step_dto import SharedStepStepDto
from src.client.generated.models.test_case_patch_v2_dto import TestCasePatchV2Dto
from src.client.generated.models.test_case_scenario_v2_dto import TestCaseScenarioV2Dto
from src.services.attachment_service import AttachmentService
from src.services.test_layer_service import TestLayerService
from src.utils.links import normalize_links
from src.utils.schema_hint import generate_schema_hint

# Maximum lengths based on API constraints
MAX_NAME_LENGTH = 255
MAX_PRECONDITION_LENGTH = 1000
MAX_TAG_LENGTH = 255
MAX_BODY_LENGTH = 10000  # Step body limit

logger = logging.getLogger(__name__)


class ResolvedCustomFieldInfo(TypedDict):
    id: int
    project_cf_id: int
    required: bool
    single_select: bool | None
    values: list[str]
    values_map: dict[str, int | None]


class CustomFieldDisplay(TypedDict):
    name: str
    required: bool
    values: list[str]


@dataclass
class TestCaseUpdate:
    """Data object for updating a test case."""

    name: str | None = None
    description: str | None = None
    precondition: str | None = None
    steps: list[dict[str, object]] | None = None
    tags: list[str] | None = None
    attachments: list[dict[str, str]] | None = None
    custom_fields: dict[str, str | list[str]] | None = None
    allow_new_values: bool | None = None
    automated: bool | None = None
    expected_result: str | None = None
    status_id: int | None = None
    test_layer_id: int | None = None
    test_layer_name: str | None = None
    workflow_id: int | None = None
    links: list[dict[str, str]] | None = None
    issues: list[str] | None = None
    remove_issues: list[str] | None = None
    clear_issues: bool | None = None
    integration_id: int | None = None
    integration_name: str | None = None


@dataclass
class TestCaseUpdateResult:
    """Updated case and descriptions of fields whose persisted values changed."""

    test_case: TestCaseDto
    changes: list[str]


@dataclass
class DeleteResult:
    """Result of a delete operation."""

    test_case_id: int
    status: str  # "archived", "already_archived", "not_found"
    message: str
    name: str | None = None


@dataclass
class TestCaseUpsertResult:
    """Structured result of an upsert by external key."""

    action: str  # created | updated | unchanged | conflict | skipped_possible_duplicate
    id: int | None
    ids: list[int] | None  # conflict / skipped_possible_duplicate
    changed_fields: list[str]
    name: str | None
    url: str | None


class TestCaseService:
    """Service for managing Test Cases in Allure TestOps."""

    def __init__(
        self,
        client: AllureClient,
        attachment_service: AttachmentService | None = None,
        test_layer_service: TestLayerService | None = None,
    ) -> None:
        self._client = client
        self._project_id = client.get_project()
        self._attachment_service = attachment_service or AttachmentService(self._client)
        self._test_layer_service = test_layer_service or TestLayerService(self._client)
        # {project_id: {name: {"id": int, "values": list[str]}}}
        self._cf_cache: dict[int, dict[str, ResolvedCustomFieldInfo]] = {}

    async def create_test_case(  # noqa: C901
        self,
        name: str,
        description: str | None = None,
        steps: list[dict[str, object]] | None = None,
        tags: list[str] | None = None,
        attachments: list[dict[str, str]] | None = None,
        custom_fields: dict[str, str | list[str]] | None = None,
        allow_new_values: bool = False,
        test_layer_id: int | None = None,
        test_layer_name: str | None = None,
        issues: list[str] | None = None,
        integration_id: int | None = None,
        integration_name: str | None = None,
        precondition: str | None = None,
        expected_result: str | None = None,
        links: list[dict[str, str]] | None = None,
    ) -> TestCaseOverviewDto:
        """Create a new test case.

        Args:
            name: The name of the test case.
            description: Optional description.
            steps: Optional list of steps [{'action': '...', 'expected': '...', 'attachments': [...]}]
            tags: Optional list of tags.
            attachments: Optional list of test-case level attachments.
            custom_fields: Optional dictionary of custom fields (Name -> Value).
            test_layer_id: Optional test layer ID to assign to the test case.
            test_layer_name: Optional test layer name to assign to the test case.
            issues: Optional list of issue keys to link (e.g., 'PROJ-123').
            integration_id: Optional integration ID for issue linking (required when multiple exist).
            integration_name: Optional integration name for issue linking (mutually exclusive with integration_id).
            precondition: Optional precondition text for the test case.
            expected_result: Optional expected result for the test case.
            links: Optional list of external links. Each dict has ``name``, ``url``, and optional ``type``.

        Returns:
            The created test case overview.

        Raises:
            AllureAPIError: If the API request fails.
            AllureValidationError: If validation fails.
        """
        # 1. Input Validation
        self._validate_project_id(self._project_id)
        self._validate_name(name)
        self._validate_steps(steps)
        self._validate_tags(tags)
        self._validate_attachments(attachments)
        self._validate_custom_fields(custom_fields)

        # 2. Resolve test layer if provided
        resolved_test_layer_id = await self._validate_test_layer(
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
        )

        # 3. Resolve custom fields if provided
        resolved_custom_fields: list[CustomFieldValueWithCfDto] = []
        if custom_fields:
            project_cfs = await self._get_resolved_custom_fields(self._project_id)
            missing_fields: list[str] = []
            invalid_values: list[str] = []

            for key, value in custom_fields.items():
                cf_info = project_cfs.get(key)
                if cf_info is None:
                    missing_fields.append(key)
                    continue

                cf_id = cf_info["id"]
                allowed_values = cf_info["values"]
                values_map = cf_info["values_map"]

                input_values = [value] if isinstance(value, str) else value

                if allowed_values:
                    invalid_for_field = False
                    for item in input_values:
                        if item not in allowed_values:
                            if not allow_new_values:
                                invalid_values.append(f"'{key}': '{item}' (Allowed: {', '.join(allowed_values)})")
                                invalid_for_field = True
                    if invalid_for_field:
                        continue
                else:
                    # Field has no predefined values — refuse unknown values by default
                    if not allow_new_values:
                        for item in input_values:
                            invalid_values.append(
                                f"'{key}': '{item}' (Field has no predefined values; "
                                f"use allow_new_values=True to create new values or "
                                f"create via create_custom_field_value first)"
                            )
                        continue

                for item in input_values:
                    val_id = values_map.get(item)
                    resolved_custom_fields.append(
                        CustomFieldValueWithCfDto(custom_field=CustomFieldDto(id=cf_id, name=key), id=val_id, name=item)
                    )

            error_messages = []

            if missing_fields:
                available = sorted(project_cfs.keys())
                missing_list_str = "\n".join([f"- {name}" for name in missing_fields])
                msg = f"The following custom fields were not found in project {self._project_id}:\n{missing_list_str}"
                if available:
                    msg += f"\n\nAvailable custom fields in project {self._project_id}:\n" + "\n".join(
                        [f"- {n}" for n in available]
                    )
                suggestions = self._suggest_field_names(missing_fields, available)
                if suggestions:
                    msg += "\n\n" + "\n".join(suggestions)
                error_messages.append(msg)

            if invalid_values:
                invalid_list_str = "\n".join([f"- {item}" for item in invalid_values])
                error_messages.append(f"The following custom field values are invalid:\n{invalid_list_str}")

            if error_messages:
                full_error_msg = "\n\n".join(error_messages) + (
                    "\n\nUsage Hint:\n"
                    "1. Exclude all missing custom fields from your request.\n"
                    "2. Correct any invalid values to match the allowed options.\n"
                    "3. Only include fields that explicitly exist in the project configuration.\n"
                    "4. To create new values for a field, pass "
                    "allow_new_values=True or use create_custom_field_value first."
                )
                raise AllureValidationError(full_error_msg)

        # 4. Create TestCaseCreateV2Dto with validation
        tag_dtos = self._build_tag_dtos(tags)
        link_dtos: list[ExternalLinkDto] | None = None
        if links is not None:
            link_dtos = [
                ExternalLinkDto(name=name_, url=url_, type=link_type_)
                for name_, url_, link_type_ in normalize_links(links)
            ]
        try:
            data = TestCaseCreateV2Dto(
                project_id=self._project_id,
                name=name,
                description=description,
                tags=tag_dtos,
                custom_fields=resolved_custom_fields,
                test_layer_id=resolved_test_layer_id,
                precondition=precondition,
                expected_result=expected_result,
                links=link_dtos,
            )
        except PydanticValidationError as e:
            hint = generate_schema_hint(TestCaseCreateV2Dto)
            raise AllureValidationError(f"Invalid test case data: {e}", suggestions=[hint]) from e

        # 5. Create the test case
        created_test_case = await self._client.create_test_case(data)
        test_case_id = created_test_case.id

        if test_case_id is None:
            raise AllureValidationError("Failed to get test case ID from created test case")

        # 6. Add steps and attachments with rollback on failure
        try:
            # Add steps one by one via separate API calls
            last_step_id: int | None = None
            last_step_id = await self._add_steps(test_case_id, steps, last_step_id)

            # Add global attachments (appended at end of steps)
            await self._add_global_attachments(test_case_id, attachments, last_step_id)

            # Add issue links
            if issues:
                await self.add_issues_to_test_case(
                    test_case_id,
                    issues,
                    integration_id=integration_id,
                    integration_name=integration_name,
                )
        except Exception as e:
            # Rollback: delete the partially created test case
            try:
                await self._client.delete_test_case(test_case_id)
            except Exception as rollback_error:
                # Log but don't raise the rollback error to keep the original error primary
                logger.error(f"Rollback failed for test case {test_case_id}: {rollback_error}")
                pass

            if isinstance(e, (AllureValidationError, AllureAPIError)):
                # Refine message to indicate rollback
                raise type(e)(f"Test case creation failed and was rolled back: {e}") from e
            raise AllureAPIError(f"Test case creation failed and was rolled back: {e}") from e

        return created_test_case

    async def get_test_case(self, test_case_id: int) -> TestCaseDtoWithCF:
        """Retrieve a test case by ID.

        Args:
            test_case_id: ID of the test case.

        Returns:
            The test case DTO.
        """
        return await self._client.get_test_case(test_case_id)

    async def get_custom_fields(self, name: str | None = None) -> list[CustomFieldDisplay]:
        """Get custom fields for the project with optional name filtering.

        This method uses the internal cache to avoid duplicate API calls when
        both get_custom_fields and create_test_case are used in the same session.
        """
        # Use cached resolution method to get field mapping
        cf_mapping = await self._get_resolved_custom_fields(self._project_id)

        result: list[CustomFieldDisplay] = []
        filter_name = name.lower() if name else None

        # Convert the cached mapping back to the display format
        for field_name, field_info in cf_mapping.items():
            if filter_name and filter_name not in field_name.lower():
                continue

            result.append({"name": field_name, "required": field_info["required"], "values": field_info["values"]})

        return result

    async def get_test_case_custom_fields_values(self, test_case_id: int) -> dict[str, str | list[str]]:
        """Fetch custom field values for a test case.

        Returns:
            Dictionary of {custom_field_name: value(s)}.
            Single value return as scalar, multiple/empty as list.
        """
        cfs = await self._client.get_test_case_custom_fields(test_case_id, self._project_id)
        result: dict[str, str | list[str]] = {}
        for cf in cfs:
            if cf.custom_field and cf.custom_field.custom_field and cf.custom_field.custom_field.name:
                name = cf.custom_field.custom_field.name
                values = cf.values or []
                # Normalize: Single value -> Scalar, else List
                if len(values) == 1:
                    single_name = values[0].name
                    result[name] = single_name if single_name is not None else []
                else:
                    result[name] = [v.name for v in values if v.name is not None]
        return result

    async def update_test_case_custom_fields(
        self,
        test_case_id: int,
        custom_fields: dict[str, str | list[str]],
        allow_new_values: bool = False,
    ) -> list[CustomFieldValueWithCfDto]:
        """Update only custom fields via dedicated endpoint.

        Args:
            test_case_id: ID of the test case.
            custom_fields: Mapping of Names -> Value(s).
            allow_new_values: If True, allow values not in the field's allowed list.

        Returns:
            List of updated CF DTOs.
        """
        resolved_dtos = await self._build_custom_field_dtos(
            self._project_id, custom_fields, allow_new_values=allow_new_values
        )
        await self._client.update_test_case_custom_fields(test_case_id, resolved_dtos)
        return resolved_dtos

    async def update_test_case_with_changes(  # noqa: C901
        self, test_case_id: int, data: TestCaseUpdate
    ) -> TestCaseUpdateResult:
        """Update a case and describe only changes observed in persisted state."""
        # Preserve the existing validation order: reject malformed steps before
        # making any reads that could fail for unrelated API reasons.
        self._validate_steps(data.steps)
        before_case = await self.get_test_case(test_case_id)
        before_scenario = None
        if data.steps is not None or data.attachments is not None:
            before_scenario = await self._client.get_test_case_scenario(test_case_id)
        before_custom_fields = None
        if data.custom_fields is not None:
            before_custom_fields = await self.get_test_case_custom_fields_values(test_case_id)

        updated_case = await self.update_test_case(test_case_id, data)

        changes: list[str] = []
        scalar_specs: tuple[tuple[str, str, Callable[[object], str]], ...] = (
            ("name", "name", lambda value: f"name='{value}'"),
            ("description", "description", lambda _value: "description"),
            ("precondition", "precondition", lambda _value: "precondition updated"),
            ("automated", "automated", lambda value: f"automated={value}"),
            ("expected_result", "expected_result", lambda _value: "expected result updated"),
        )
        for field_name, _label, formatter in scalar_specs:
            before_value = getattr(before_case, field_name, None)
            after_value = getattr(updated_case, field_name, None)
            if before_value != after_value:
                changes.append(formatter(after_value))

        before_tag_names = sorted(tag.name for tag in before_case.tags or [] if tag.name)
        after_tag_names = sorted(tag.name for tag in updated_case.tags or [] if tag.name)
        if before_tag_names != after_tag_names:
            changes.append("tags updated")

        before_status = before_case.status.id if before_case.status else None
        after_status = updated_case.status.id if updated_case.status else None
        if before_status != after_status:
            changes.append("status updated")
        before_layer = before_case.test_layer.id if before_case.test_layer else None
        after_layer = updated_case.test_layer.id if updated_case.test_layer else None
        if before_layer != after_layer:
            changes.append("test layer updated")
        before_workflow = before_case.workflow.id if before_case.workflow else None
        after_workflow = updated_case.workflow.id if updated_case.workflow else None
        if before_workflow != after_workflow:
            changes.append("workflow updated")
        if normalize_links(before_case.links or []) != normalize_links(updated_case.links or []):
            changes.append("links updated")

        if before_scenario is not None:
            after_scenario = await self._client.get_test_case_scenario(test_case_id)
            before_step_signatures, before_attachment_signatures = self._scenario_change_signatures(before_scenario)
            after_step_signatures, after_attachment_signatures = self._scenario_change_signatures(after_scenario)
            if data.steps is not None and before_step_signatures != after_step_signatures:
                changes.append("steps updated")
            if data.attachments is not None and before_attachment_signatures != after_attachment_signatures:
                changes.append("attachments updated")

        if before_custom_fields is not None:
            after_custom_fields = await self.get_test_case_custom_fields_values(test_case_id)
            before_normalized = self._normalize_custom_field_values_map(before_custom_fields, drop_empty=False)
            after_normalized = self._normalize_custom_field_values_map(after_custom_fields, drop_empty=False)
            if before_normalized != after_normalized:
                changes.append("custom fields updated")

        before_issues = self._issue_identities(before_case)
        after_issues = self._issue_identities(updated_case)
        added_issues = sorted(after_issues.keys() - before_issues.keys())
        removed_issues = sorted(before_issues.keys() - after_issues.keys())
        if data.clear_issues and before_issues and not after_issues:
            changes.append("cleared all issues")
        else:
            if added_issues:
                names = sorted(after_issues[issue] for issue in added_issues)
                changes.append(f"added {len(added_issues)} issues ({', '.join(names)})")
            if removed_issues:
                names = sorted(before_issues[issue] for issue in removed_issues)
                changes.append(f"removed {len(removed_issues)} issues ({', '.join(names)})")

        return TestCaseUpdateResult(test_case=updated_case, changes=changes)

    @staticmethod
    def _scenario_change_signatures(scenario: TestCaseScenarioV2Dto) -> tuple[list[object], list[object]]:
        """Split scenario entries into body/shared steps and top-level attachments."""
        step_signatures: list[object] = []
        attachment_signatures: list[object] = []
        for wrapper in scenario.steps or []:
            actual = wrapper.actual_instance
            if actual is None:
                signature = wrapper.model_dump(mode="json", exclude_none=True)
                step_signatures.append(TestCaseService._remove_scenario_ids(signature))
                continue
            signature = actual.model_dump(mode="json", exclude_none=True)
            normalized_signature = TestCaseService._remove_scenario_ids(signature)
            target = attachment_signatures if isinstance(actual, AttachmentStepDto) else step_signatures
            target.append(normalized_signature)
        return step_signatures, attachment_signatures

    @staticmethod
    def _issue_identities(case: TestCaseDto) -> dict[tuple[str, int | None], str]:
        """Return issue identities with names for display and IDs as a fallback."""
        issue_identities: dict[tuple[str, int | None], str] = {}
        for issue in getattr(case, "issues", None) or []:
            name = getattr(issue, "name", None)
            issue_id = getattr(issue, "id", None)
            if not name and issue_id is None:
                continue
            integration_id = getattr(issue, "integration_id", None)
            identity = (name.casefold() if name else f"id:{issue_id}", integration_id)
            issue_identities[identity] = name or f"id:{issue_id}"
        return issue_identities

    @staticmethod
    def _remove_scenario_ids(value: object) -> object:
        """Strip server-generated IDs so recreated equivalent steps compare equal."""
        if isinstance(value, dict):
            normalized: dict[str, object] = {}
            for key, item in value.items():
                if key in {"id", "step_id", "stepId"}:
                    continue
                norm_item = TestCaseService._remove_scenario_ids(item)
                if key == "steps" and norm_item == []:
                    continue
                normalized[key] = norm_item
            return normalized
        if isinstance(value, list):
            return [TestCaseService._remove_scenario_ids(item) for item in value]
        return value

    async def update_test_case(self, test_case_id: int, data: TestCaseUpdate) -> TestCaseDto:  # noqa: C901
        """Update an existing test case.

        Args:
            test_case_id: ID of the test case.
            data: Update data.

        Returns:
            The updated test case.
        """
        # 0. Validate step input the same way create_test_case does
        self._validate_steps(data.steps)

        # 1. Fetch current state for idempotency and partial updates
        current_case = await self.get_test_case(test_case_id)
        project_id = current_case.project_id or self._project_id

        # 2. Check if we can use the dedicated CF endpoint
        # If ONLY custom_fields are provided, use the dedicated endpoint
        has_metadata_changes = any(
            [
                data.name is not None,
                data.description is not None,
                data.precondition is not None,
                data.tags is not None,
                data.automated is not None,
                data.expected_result is not None,
                data.status_id is not None,
                data.test_layer_id is not None,
                data.workflow_id is not None,
                data.links is not None,
                data.issues is not None,
                data.remove_issues is not None,
                data.clear_issues is not None,
            ]
        )
        has_scenario_changes = data.steps is not None or data.attachments is not None
        if data.custom_fields is not None and not (has_metadata_changes or has_scenario_changes):
            current_cf_values = await self.get_test_case_custom_fields_values(test_case_id)
            current_normalized = self._normalize_custom_field_values_map(current_cf_values, drop_empty=False)
            desired_normalized = self._normalize_custom_field_values_map(data.custom_fields, drop_empty=False)
            if current_normalized == desired_normalized:
                return current_case
            await self.update_test_case_custom_fields(
                test_case_id, data.custom_fields, allow_new_values=bool(data.allow_new_values)
            )
            updated_case = await self.get_test_case(test_case_id)
            return updated_case if updated_case is not None else current_case

        resolved_project_id = current_case.project_id or self._project_id if current_case else self._project_id

        # 3. Resolve & validate every mutating input BEFORE any write (GH-520).
        pending_cf_patch: list[CustomFieldValueWithCfDto] | None = None
        pending_cf_has_change = False
        # 5. Handle Custom Fields in mixed update (replacement)
        if data.custom_fields is not None:
            # For mixed updates via patch13, we need to provide the FULL list of custom fields
            # since the API replaces them. We merge current + updates.
            current_cf_dtos = await self._client.get_test_case_custom_fields(test_case_id, project_id)

            # Build map of {field_name: CustomFieldValueWithCfDto[]}
            # We use list of DTOs to support multi-value fields in the map
            cf_map: dict[str, list[CustomFieldValueWithCfDto]] = {}
            for cf in current_cf_dtos:
                if cf.custom_field and cf.custom_field.custom_field and cf.custom_field.custom_field.name:
                    fname = cf.custom_field.custom_field.name
                    fid = cf.custom_field.custom_field.id
                    cf_map[fname] = [
                        CustomFieldValueWithCfDto(
                            custom_field=CustomFieldDto(id=fid, name=fname),
                            id=v.id,
                            name=v.name,
                        )
                        for v in (cf.values or [])
                    ]

            # Resolve New Field DTOs
            new_cf_dtos = await self._build_custom_field_dtos_legacy(
                project_id, data.custom_fields, allow_new_values=bool(data.allow_new_values)
            )

            # Merge into map
            for cf_dto in new_cf_dtos:
                custom_field = cf_dto.custom_field
                if custom_field is None or custom_field.name is None:
                    continue
                fname = custom_field.name
                if cf_dto.id is None and cf_dto.name is None:  # Clear indicator in building logic
                    cf_map.pop(fname, None)
                else:
                    # _build_custom_field_dtos_legacy returns flattened list, so we group them
                    if fname not in cf_map or data.custom_fields.get(fname) is not None:
                        # If explicitly mentioned in updates, replace entire field value list
                        cf_map[fname] = [cf_dto]
                    else:
                        # Append? No, the legacy builder for patch13 is tricky.
                        # Actually, if it's in data.custom_fields, we should have processed it already.
                        pass

            # Flatten map back to list
            final_cfs: list[CustomFieldValueWithCfDto] = []
            for item_list in cf_map.values():
                final_cfs.extend(item_list)

            current_cf_values = await self.get_test_case_custom_fields_values(test_case_id)
            current_normalized = self._normalize_custom_field_values_map(current_cf_values, drop_empty=True)
            desired_normalized = self._normalize_custom_field_values_map(data.custom_fields, drop_empty=True)
            if current_normalized != desired_normalized:
                pending_cf_patch = final_cfs
                pending_cf_has_change = True
            else:
                pending_cf_patch = None
                pending_cf_has_change = False

        # 3b. Issue validation
        pending_issue_dtos: list[IssueDto] | None = None
        if data.issues:
            pending_issue_dtos = await self._build_issue_dtos(
                data.issues,
                integration_id=data.integration_id,
                integration_name=data.integration_name,
                project_id=resolved_project_id,
            )

        # 4. Handle Metadata Patches
        patch_kwargs, has_changes = await self._prepare_field_updates(current_case, data)

        if data.test_layer_id is not None or data.test_layer_name is not None:
            current_test_layer_id = current_case.test_layer.id if current_case.test_layer else None
            resolved_layer_id = None
            skip_validation = False

            if data.test_layer_id is not None and data.test_layer_name is None:
                if data.test_layer_id == current_test_layer_id:
                    skip_validation = True
                    resolved_layer_id = data.test_layer_id

            if not skip_validation:
                # Resolve the ID using the validation helper
                # Note: _validate_test_layer handles mutual exclusivity check
                resolved_layer_id = await self._validate_test_layer(
                    test_layer_id=data.test_layer_id,
                    test_layer_name=data.test_layer_name,
                )

            current_test_layer_id = current_case.test_layer.id if current_case.test_layer else None

            # Only update if the resolved ID is different (and not None)
            if resolved_layer_id is not None and resolved_layer_id != current_test_layer_id:
                # Add to patch_kwargs which is now initialized
                patch_kwargs["test_layer_id"] = resolved_layer_id
                has_changes = True

        if pending_cf_has_change:
            patch_kwargs["customFields"] = pending_cf_patch
            has_changes = True

        # 6. Handle Scenario
        scenario_dto_v2 = await self._prepare_scenario_update(test_case_id, data)
        if scenario_dto_v2:
            has_changes = True

        if data.clear_issues:
            # Use current_case fetched at step 1 instead of re-fetching
            if current_case and current_case.issues:
                existing_keys = [i.name for i in current_case.issues if i.name]
                if existing_keys:
                    await self.remove_issues_from_test_case(test_case_id, existing_keys, project_id=resolved_project_id)

        if data.remove_issues:
            await self.remove_issues_from_test_case(test_case_id, data.remove_issues, project_id=resolved_project_id)

        if data.issues and pending_issue_dtos is not None:
            existing_issue_pairs = {(i.name.upper(), i.integration_id) for i in (current_case.issues or []) if i.name}
            filtered = [
                d
                for d in pending_issue_dtos
                if d.name is not None and (d.name.upper(), d.integration_id) not in existing_issue_pairs
            ]
            if filtered:
                from src.client.generated.api.test_case_bulk_controller_api import TestCaseBulkControllerApi

                bulk_api = TestCaseBulkControllerApi(self._client.api_client)
                selection = TestCaseTreeSelectionDto(project_id=resolved_project_id, leafs_include=[test_case_id])
                await bulk_api.issue_add1(TestCaseBulkIssueDto(issues=filtered, selection=selection))

        issue_writes_done = bool(data.clear_issues or data.remove_issues or data.issues)
        if not has_changes:
            if issue_writes_done:
                refreshed = await self.get_test_case(test_case_id)
                return refreshed if refreshed is not None else current_case
            return current_case
        # 5. Apply patch
        # 7. Apply Update
        try:
            patch_data = TestCasePatchV2Dto(**patch_kwargs)
            await self._client.update_test_case(test_case_id, patch_data)
        except PydanticValidationError as e:
            hint = generate_schema_hint(TestCasePatchV2Dto)
            raise AllureValidationError(f"Invalid update data: {e}", suggestions=[hint]) from e

        # 8. Apply Scenario Re-creation
        if scenario_dto_v2 and scenario_dto_v2.steps is not None:
            await self._recreate_scenario(test_case_id, scenario_dto_v2.steps)

        updated_case = await self.get_test_case(test_case_id)
        return updated_case if updated_case is not None else current_case

    async def delete_test_case(self, test_case_id: int) -> DeleteResult:
        """Archive/soft-delete a test case."""
        # 1. Verify existence (idempotency check)
        try:
            test_case = await self.get_test_case(test_case_id)
            # Idempotency: Check if already archived
            # Note: exact status name depends on Allure configuration, checking common ones
            if test_case.status and test_case.status.name and test_case.status.name.lower() in ("archived", "deleted"):
                return DeleteResult(
                    test_case_id=test_case_id,
                    status="already_archived",
                    name=test_case.name,
                    message=f"Test Case {test_case_id} was already archived (Status: {test_case.status.name}).",
                )
        except (AllureNotFoundError, TestCaseNotFoundError):
            return DeleteResult(
                test_case_id=test_case_id,
                status="not_found",
                message=f"Test Case {test_case_id} was not found; no archive was confirmed.",
            )

        # 2. Perform deletion
        await self._client.delete_test_case(test_case_id)

        # 3. Log the action
        logger.info(
            "Test case archived",
            extra={
                "test_case_id": test_case_id,
                "test_case_name": test_case.name,
                "action": "delete",
                "result": "archived",
            },
        )

        return DeleteResult(
            test_case_id=test_case_id,
            status="archived",
            name=test_case.name,
            message=f"Test Case {test_case_id}: '{test_case.name}' has been archived.",
        )

    async def list_archived_ids(self, test_case_ids: list[int] | None = None, page_size: int = 100) -> list[int]:
        """List archived/deleted test case IDs, optionally restricted to requested IDs."""
        self._validate_cleanup_request(test_case_ids, page_size)

        archived_ids: list[int] = []
        page = 0
        while True:
            result_page = await self._client.list_deleted_test_cases(
                project_id=self._project_id,
                page=page,
                size=page_size,
            )
            rows = result_page.content or []
            if not rows:
                break

            for row in rows:
                if row.id is None:
                    continue
                archived_ids.append(row.id)

            if len(rows) < page_size:
                break
            page += 1

        archived_ids = list(dict.fromkeys(archived_ids))
        if test_case_ids is not None:
            requested_ids = list(dict.fromkeys(test_case_ids))
            missing_ids = [item for item in requested_ids if item not in archived_ids]
            if missing_ids:
                raise AllureValidationError(
                    f"Test case IDs are not archived in project {self._project_id}: {missing_ids}"
                )
            return requested_ids
        return archived_ids

    def _validate_cleanup_request(self, test_case_ids: list[int] | None, page_size: int) -> None:
        self._validate_project_id(self._project_id)
        if not isinstance(page_size, int) or page_size <= 0:
            raise AllureValidationError("page_size must be a positive integer")
        if test_case_ids is not None and any(
            not isinstance(item, int) or isinstance(item, bool) or item <= 0 for item in test_case_ids
        ):
            raise AllureValidationError("test_case_ids must contain positive integers")

    async def cleanup_archived(self, page_size: int = 100, test_case_ids: list[int] | None = None) -> int:
        """Permanently delete selected or all archived/deleted test cases in the current project."""
        archived_ids = await self.list_archived_ids(test_case_ids=test_case_ids, page_size=page_size)
        deleted_count = 0
        for test_case_id in archived_ids:
            try:
                await self._client.delete_test_case(test_case_id, force=True)
                deleted_count += 1
            except AllureNotFoundError:
                logger.debug("Test case %s was already permanently removed.", test_case_id)

        return deleted_count

    async def add_shared_step_to_case(
        self,
        test_case_id: int,
        shared_step_id: int,
        position: int | None = None,
    ) -> TestCaseDto:
        """Add a shared step reference to a test case.

        Args:
            test_case_id: Target test case ID.
            shared_step_id: ID of the shared step to link.
            position: Optional 0-indexed position. None = append.

        Returns:
            Updated test case DTO.
        """
        # 1. Determine position (after_id)
        scen = await self._client.get_test_case_scenario(test_case_id)
        current_steps = scen.steps if scen and scen.steps else []

        after_id: int | None = None
        if position is None:
            # Append: find the last step ID
            if current_steps:
                last_step = current_steps[-1]
                if last_step.actual_instance:
                    after_id = getattr(last_step.actual_instance, "id", None)
        elif position == 0:
            # Insert at start
            after_id = None
        else:
            # Insert at position
            if position < 0 or position > len(current_steps):
                raise AllureValidationError(f"Position {position} is out of bounds (0-{len(current_steps)})")
            # We insert AFTER the step at (position - 1)
            prev_step = current_steps[position - 1]
            if prev_step.actual_instance:
                after_id = getattr(prev_step.actual_instance, "id", None)

        # 2. Create the step reference
        step_dto = self._build_scenario_step_dto(
            test_case_id=test_case_id,
            shared_step_id=shared_step_id,
        )

        await self._client.create_scenario_step(
            test_case_id=test_case_id,
            step=step_dto,
            after_id=after_id,
        )

        return await self.get_test_case(test_case_id)

    async def remove_shared_step_from_case(
        self,
        test_case_id: int,
        shared_step_id: int,
    ) -> TestCaseDto:
        """Remove all references to a shared step from a test case.

        Args:
            test_case_id: Target test case ID.
            shared_step_id: ID of the shared step to unlink.

        Returns:
            Updated test case DTO.
        """
        scen = await self._client.get_test_case_scenario(test_case_id)
        if not scen or not scen.steps:
            return await self.get_test_case(test_case_id)

        steps_to_delete = []
        for step in scen.steps:
            if step.actual_instance and isinstance(step.actual_instance, SharedStepStepDto):
                if step.actual_instance.shared_step_id == shared_step_id:
                    steps_to_delete.append(getattr(step.actual_instance, "id", None))

        if not steps_to_delete:
            raise AllureValidationError(f"Shared Step {shared_step_id} not found in Test Case {test_case_id}")

        for step_id in steps_to_delete:
            if step_id:
                await self._client.delete_scenario_step(step_id)

        return await self.get_test_case(test_case_id)

    async def add_issues_to_test_case(
        self,
        test_case_id: int,
        issues: list[str],
        integration_id: int | None = None,
        integration_name: str | None = None,
        project_id: int | None = None,
    ) -> None:
        """Add issue links to a test case.

        Args:
            test_case_id: The test case ID.
            issues: List of issue keys (e.g. "PROJ-123").
            integration_id: Optional integration ID (required when multiple exist).
            integration_name: Optional integration name (mutually exclusive with integration_id).
        """
        if not issues:
            return

        # 1. Resolve integrations and build IssueDtos
        current_case = await self.get_test_case(test_case_id)
        resolved_project_id = project_id or current_case.project_id or self._project_id

        issue_dtos = await self._build_issue_dtos(
            issues,
            integration_id=integration_id,
            integration_name=integration_name,
            project_id=resolved_project_id,
        )

        # Idempotency Filter: Only link issues not already present for the same integration
        existing_issue_pairs = {(i.name.upper(), i.integration_id) for i in (current_case.issues or []) if i.name}
        issue_dtos = [
            io
            for io in issue_dtos
            if io.name is not None and (io.name.upper(), io.integration_id) not in existing_issue_pairs
        ]

        if not issue_dtos:
            return

        # 2. Build selection
        selection = TestCaseTreeSelectionDto(project_id=resolved_project_id, leafs_include=[test_case_id])

        # 3. Call Bulk API
        from src.client.generated.api.test_case_bulk_controller_api import TestCaseBulkControllerApi

        bulk_api = TestCaseBulkControllerApi(self._client.api_client)

        bulk_dto = TestCaseBulkIssueDto(issues=issue_dtos, selection=selection)
        await bulk_api.issue_add1(bulk_dto)

    async def remove_issues_from_test_case(
        self, test_case_id: int, issues: list[str], project_id: int | None = None
    ) -> None:
        """Remove issue links from a test case.

        Args:
            test_case_id: The test case ID.
            issues: List of issue keys to remove.
        """
        if not issues:
            return

        # 1. Fetch current issues to get their IDs
        current_case = await self.get_test_case(test_case_id)
        if not current_case.issues:
            return
        resolved_project_id = project_id or current_case.project_id or self._project_id

        # 2. Find IDs of issues to remove
        issues_to_remove_ids = []
        issues_set = set(issues)

        for issue in current_case.issues:
            if issue.name and issue.name in issues_set and issue.id:
                issues_to_remove_ids.append(issue.id)

        if not issues_to_remove_ids:
            return

        # 3. Call Bulk API with IDs
        selection = TestCaseTreeSelectionDto(project_id=resolved_project_id, leafs_include=[test_case_id])

        from src.client.generated.api.test_case_bulk_controller_api import TestCaseBulkControllerApi
        from src.client.generated.models.test_case_bulk_entity_ids_dto import TestCaseBulkEntityIdsDto

        bulk_api = TestCaseBulkControllerApi(self._client.api_client)

        bulk_dto = TestCaseBulkEntityIdsDto(ids=issues_to_remove_ids, selection=selection)
        await bulk_api.issue_remove1(bulk_dto)

    async def unlink_issue_from_test_case(self, test_case_id: int, issue_id: int | str) -> bool:
        """Remove one issue link from a test case.

        The caller may provide either Allure's internal issue-link ID or the
        human-readable issue key. Missing links are intentionally treated as
        successful no-ops to keep the operation idempotent.

        Args:
            test_case_id: ID of the test case containing the issue link.
            issue_id: Internal issue-link ID or issue key to unlink.

        Returns:
            True when an existing link was removed, otherwise False.

        Raises:
            AllureValidationError: If either identifier is invalid.
            TestCaseNotFoundError: If the test case does not exist.
        """
        if isinstance(test_case_id, bool) or not isinstance(test_case_id, int) or test_case_id <= 0:
            raise AllureValidationError("Test case ID must be a positive integer")
        if isinstance(issue_id, bool) or not isinstance(issue_id, (int, str)):
            raise AllureValidationError("Issue ID must be a non-empty string or positive integer")

        issue_identifier = str(issue_id).strip()
        if not issue_identifier or (isinstance(issue_id, int) and issue_id <= 0):
            raise AllureValidationError("Issue ID must be a non-empty string or positive integer")

        current_case = await self.get_test_case(test_case_id)
        if current_case.issues is None:
            raise AllureAPIError(f"Unable to retrieve issue links for Test Case ID {test_case_id}")

        matched_issue = self._resolve_issue_link(current_case.issues, issue_identifier)
        if matched_issue is None or matched_issue.id is None:
            return False

        resolved_project_id = current_case.project_id or self._project_id
        selection = TestCaseTreeSelectionDto(project_id=resolved_project_id, leafs_include=[test_case_id])

        from src.client.generated.api.test_case_bulk_controller_api import TestCaseBulkControllerApi
        from src.client.generated.models.test_case_bulk_entity_ids_dto import TestCaseBulkEntityIdsDto

        bulk_api = TestCaseBulkControllerApi(self._client.api_client)
        try:
            await bulk_api.issue_remove1(TestCaseBulkEntityIdsDto(ids=[matched_issue.id], selection=selection))
        except ApiException as exc:
            if exc.status == 404:
                # The link may have been removed after the read. Recheck the
                # test case so a concurrently deleted case still surfaces as
                # the required not-found error rather than a false success,
                # and do not treat an unchanged link as an idempotent result.
                refreshed_case = await self.get_test_case(test_case_id)
                if any(issue.id == matched_issue.id for issue in (refreshed_case.issues or [])):
                    raise AllureAPIError(
                        f"Issue {issue_identifier} is still linked to Test Case ID {test_case_id} after removal failed"
                    ) from exc
                logger.info("Issue %s was already unlinked from Test Case %s", issue_identifier, test_case_id)
                return False
            raise
        return True

    @staticmethod
    def _resolve_issue_link(issues: list[IssueDto], issue_identifier: str) -> IssueDto | None:
        """Find exactly one issue link matching an internal ID or issue key."""
        matched_issues = [
            issue
            for issue in issues
            if (issue.id is not None and str(issue.id) == issue_identifier)
            or (issue.name is not None and issue.name.casefold() == issue_identifier.casefold())
        ]
        if not matched_issues:
            return None
        if len(matched_issues) > 1:
            raise AllureValidationError(
                f"Issue key '{issue_identifier}' matches multiple links. Provide the internal issue-link ID instead."
            )
        return matched_issues[0]

    MAX_ISSUE_KEY_LENGTH = 50
    ISSUE_KEY_PATTERN = re.compile(r"^[A-Z0-9]+-\d+$", re.IGNORECASE)

    async def _build_issue_dtos(
        self,
        issues: list[str],
        integration_id: int | None = None,
        integration_name: str | None = None,
        project_id: int | None = None,
    ) -> list[IssueDto]:
        """Convert issue keys to IssueDto objects with resolved integration IDs.

        Validation:
        - Checks issue key format (e.g., PROJ-123).
        - Resolves integration ID using IntegrationService.
        - AC#6: Auto-selects when only one integration exists.
        - AC#7: Errors when multiple integrations exist and none specified.
        """
        if not issues:
            return []

        # 1. Validate Issue Keys
        invalid_keys = []
        for key in issues:
            if not key or len(key) > self.MAX_ISSUE_KEY_LENGTH:
                invalid_keys.append(f"{key} (too long)")
            elif not self.ISSUE_KEY_PATTERN.match(key):
                invalid_keys.append(f"{key} (invalid format, expected PROJECT-123)")

        if invalid_keys:
            raise AllureValidationError(
                "Invalid issue keys provided:\n"
                + "\n".join(f"- {k}" for k in invalid_keys)
                + "\n\nHint: Issue keys must follow the format 'PROJECT-123' (alphanumeric prefix, hyphen, number)."
            )

        # 2. Resolve Integration using IntegrationService
        from src.services.integration_service import IntegrationService

        integration_service = IntegrationService(self._client)
        target_integration_id = await integration_service.resolve_integration_for_issues(
            integration_id=integration_id,
            integration_name=integration_name,
            project_id=project_id or self._project_id,
        )

        # 3. Build DTOs
        dtos = []
        for key in issues:
            dto = IssueDto(name=key.upper(), integration_id=target_integration_id)  # Normalize to uppercase
            dtos.append(dto)

        return dtos

    async def _prepare_field_updates(  # noqa: C901
        self, current_case: TestCaseDto, data: TestCaseUpdate
    ) -> tuple[dict[str, object], bool]:
        """Prepare patch arguments for simple fields, tags, and custom fields."""
        patch_kwargs: dict[str, object] = {}
        has_changes = False

        if data.name is not None and data.name != current_case.name:
            patch_kwargs["name"] = data.name
            has_changes = True

        if data.description is not None and data.description != current_case.description:
            patch_kwargs["description"] = data.description
            has_changes = True

        if data.precondition is not None and data.precondition != current_case.precondition:
            patch_kwargs["precondition"] = data.precondition
            has_changes = True

        if data.automated is not None and data.automated != current_case.automated:
            patch_kwargs["automated"] = data.automated
            has_changes = True

        if data.expected_result is not None and data.expected_result != current_case.expected_result:
            patch_kwargs["expected_result"] = data.expected_result
            has_changes = True

        if data.status_id is not None:
            current_status_id = current_case.status.id if current_case.status else None
            if data.status_id != current_status_id:
                patch_kwargs["status_id"] = data.status_id
                has_changes = True

        # test_layer_id is handled centrally in update_test_case logic due to name resolution complexity
        # and validation requirements. We skip it here to avoid duplication.

        if data.workflow_id is not None:
            current_workflow_id = current_case.workflow.id if current_case.workflow else None
            if data.workflow_id != current_workflow_id:
                patch_kwargs["workflow_id"] = data.workflow_id
                has_changes = True

        if data.links is not None:
            # Simple link replacement for now
            new_links = [ExternalLinkDto(**link) for link in data.links]
            patch_kwargs["links"] = new_links
            has_changes = True

        # Tags
        if data.tags is not None:
            current_tag_names = sorted([t.name for t in (current_case.tags or []) if t.name])
            new_tag_names = sorted(data.tags)
            if current_tag_names != new_tag_names:
                patch_kwargs["tags"] = self._build_tag_dtos(data.tags)
                has_changes = True

                has_changes = True

        # Custom Fields are handled via dedicated endpoint in update_test_case
        # so we DO NOT add them to patch_kwargs here.

        return patch_kwargs, has_changes

    async def _prepare_scenario_update(self, test_case_id: int, data: TestCaseUpdate) -> TestCaseScenarioV2Dto | None:
        """Prepare the scenario DTO if steps or attachments need updating."""
        if data.steps is None and data.attachments is None:
            return None

        existing_steps = await self._get_existing_steps_to_preserve(test_case_id, data)
        final_steps_list = await self._build_final_steps_list(test_case_id, data, existing_steps)

        return TestCaseScenarioV2Dto(steps=final_steps_list)

    async def _get_existing_steps_to_preserve(
        self, test_case_id: int, data: TestCaseUpdate
    ) -> list[SharedStepScenarioDtoStepsInner]:
        """Fetch existing steps that should be preserved based on what's being updated."""
        if data.steps is not None and data.attachments is not None:
            return []  # Both provided, nothing to preserve

        existing_steps: list[SharedStepScenarioDtoStepsInner] = []
        try:
            current_scenario = await self._client.get_test_case_scenario(test_case_id)
            if not current_scenario or not current_scenario.steps:
                return existing_steps

            for step in current_scenario.steps:
                if not step.actual_instance:
                    continue
                is_attachment = isinstance(step.actual_instance, AttachmentStepDto)
                # Preserve attachments if data.attachments is None
                # Preserve body steps if data.steps is None
                if is_attachment and data.attachments is None:
                    existing_steps.append(step)
                elif not is_attachment and data.steps is None:
                    existing_steps.append(step)
        except Exception:  # noqa: S110
            pass

        return existing_steps

    async def _build_final_steps_list(
        self,
        test_case_id: int,
        data: TestCaseUpdate,
        existing_steps: list[SharedStepScenarioDtoStepsInner],
    ) -> list[SharedStepScenarioDtoStepsInner]:
        """Build the final list of steps combining new and preserved steps."""
        final_steps: list[SharedStepScenarioDtoStepsInner] = []

        # Add new or existing body steps
        if data.steps is not None:
            final_steps.extend(await self._build_steps_dtos_from_list(test_case_id, data.steps))
        else:
            for step in existing_steps:
                if step.actual_instance and not isinstance(step.actual_instance, AttachmentStepDto):
                    final_steps.append(step)

        # Add new or existing attachments
        if data.attachments is not None:
            for att in data.attachments:
                row = await self._attachment_service.upload_attachment(test_case_id, att)
                final_steps.append(
                    SharedStepScenarioDtoStepsInner(
                        actual_instance=AttachmentStepDto(type="AttachmentStepDto", attachment_id=row.id, name=row.name)
                    )
                )
        else:
            for step in existing_steps:
                if step.actual_instance and isinstance(step.actual_instance, AttachmentStepDto):
                    final_steps.append(step)

        return final_steps

    async def _build_steps_dtos_from_list(
        self, test_case_id: int, steps: list[dict[str, object]]
    ) -> list[SharedStepScenarioDtoStepsInner]:
        """Convert list of step dicts to DTOs for PATCH."""
        dtos = []
        for s in steps:
            action_raw = s.get("action")
            action = action_raw if isinstance(action_raw, str) else ""
            expected_raw = s.get("expected")
            expected = expected_raw if isinstance(expected_raw, str) else ""
            step_attachments = s.get("attachments", [])

            children: list[SharedStepScenarioDtoStepsInner] = []

            if step_attachments and isinstance(step_attachments, list):
                for sa in step_attachments:
                    if isinstance(sa, dict):
                        att_row = await self._attachment_service.upload_attachment(test_case_id, sa)
                        att_name = att_row.name if isinstance(att_row.name, str) else None
                        children.append(
                            SharedStepScenarioDtoStepsInner(
                                actual_instance=AttachmentStepDtoWithName(
                                    type="AttachmentStepDto", attachment_id=att_row.id, name=att_name
                                )
                            )
                        )

            # Recursive steps processing
            nested_steps_data = s.get("steps")
            if nested_steps_data and isinstance(nested_steps_data, list):
                nested_dtos = await self._build_steps_dtos_from_list(test_case_id, nested_steps_data)
                children.extend(nested_dtos)

            dtos.append(
                SharedStepScenarioDtoStepsInner(
                    actual_instance=StepWithExpected(
                        type="BodyStepDto",
                        body=action,
                        expected_result=expected or None,
                        steps=children or None,
                    )
                )
            )
        return dtos

    # ==========================================
    # Validation Methods
    # ==========================================

    def _validate_project_id(self, project_id: int | None) -> None:
        """Validate project ID."""
        if not isinstance(project_id, int):
            raise AllureValidationError(f"Project ID must be an integer, got {type(project_id).__name__}")
        if project_id <= 0:
            raise AllureValidationError("Project ID is required and must be positive")

    def _validate_name(self, name: str) -> None:
        """Validate test case name."""
        if not isinstance(name, str):
            raise AllureValidationError(f"Test Case name must be a string, got {type(name).__name__}")
        if not name or not name.strip():
            raise AllureValidationError("Test case name is required.")
        if len(name) > MAX_NAME_LENGTH:
            raise AllureValidationError(f"Test case name must be {MAX_NAME_LENGTH} characters or less.")

    def _validate_steps(self, steps: list[dict[str, object]] | None) -> None:
        """Validate steps list structure and content (recursively)."""
        if steps is None:
            return

        if not isinstance(steps, list):
            raise AllureValidationError(f"Steps must be a list, got {type(steps).__name__}")

        for i, step in enumerate(steps):
            if not isinstance(step, dict):
                hint = generate_schema_hint(ScenarioStepCreateDto)
                raise AllureValidationError(
                    f"Step at index {i} must be a dictionary, got {type(step).__name__}", suggestions=[hint]
                )
            self._validate_step_fields(step, f"Step {i}")

    def _validate_step_fields(self, step: dict[str, object], label: str) -> None:  # noqa: C901
        """Validate one step dictionary, including its nested steps."""
        action = step.get("action")
        expected = step.get("expected")
        step_attachments = step.get("attachments")
        nested_steps = step.get("steps")

        if action is None:
            raise AllureValidationError(f"{label}: 'action' is required and must be a non-empty string")
        if not isinstance(action, str):
            raise AllureValidationError(f"{label}: 'action' must be a string, got {type(action).__name__}")
        if not action.strip():
            raise AllureValidationError(f"{label}: 'action' is required and must be a non-empty string")
        if len(action) > MAX_BODY_LENGTH:
            raise AllureValidationError(f"{label}: 'action' must be {MAX_BODY_LENGTH} characters or less")

        if expected is not None and not isinstance(expected, str):
            raise AllureValidationError(f"{label}: 'expected' must be a string, got {type(expected).__name__}")
        if expected and len(expected) > MAX_BODY_LENGTH:
            raise AllureValidationError(f"{label}: 'expected' must be {MAX_BODY_LENGTH} characters or less")

        if step_attachments is not None:
            if not isinstance(step_attachments, list):
                hint = generate_schema_hint(AttachmentStepDto)
                raise AllureValidationError(
                    f"{label}: 'attachments' must be a list, got {type(step_attachments).__name__}",
                    suggestions=[hint],
                )
            for j, att in enumerate(step_attachments):
                if not isinstance(att, dict):
                    hint = generate_schema_hint(AttachmentStepDto)
                    raise AllureValidationError(
                        f"{label}, attachment {j}: must be a dictionary, got {type(att).__name__}",
                        suggestions=[hint],
                    )

        if nested_steps is not None:
            if not isinstance(nested_steps, list):
                hint = generate_schema_hint(ScenarioStepCreateDto)
                raise AllureValidationError(
                    f"{label}: 'steps' must be a list, got {type(nested_steps).__name__}",
                    suggestions=[hint],
                )
            for j, child in enumerate(nested_steps):
                if not isinstance(child, dict):
                    hint = generate_schema_hint(ScenarioStepCreateDto)
                    raise AllureValidationError(
                        f"{label}, step at index {j} must be a dictionary, got {type(child).__name__}",
                        suggestions=[hint],
                    )
                self._validate_step_fields(child, f"{label}.{j}")

    def _validate_tags(self, tags: list[str] | None) -> None:
        """Validate tags list."""
        if tags is None:
            return

        if not isinstance(tags, list):
            hint = generate_schema_hint(TestTagDto)
            raise AllureValidationError(f"Tags must be a list, got {type(tags).__name__}", suggestions=[hint])

        for i, tag in enumerate(tags):
            if not isinstance(tag, str):
                hint = generate_schema_hint(TestTagDto)
                raise AllureValidationError(
                    f"Tag at index {i} must be a string, got {type(tag).__name__}", suggestions=[hint]
                )
            if not tag.strip():
                raise AllureValidationError(f"Tag at index {i} cannot be empty")
            if len(tag) > MAX_TAG_LENGTH:
                raise AllureValidationError(f"Tag at index {i} must be {MAX_TAG_LENGTH} characters or less")

    def _validate_attachments(self, attachments: list[dict[str, str]] | None) -> None:
        """Validate attachments list structure."""
        if attachments is None:
            return

        if not isinstance(attachments, list):
            hint = generate_schema_hint(AttachmentStepDto)
            raise AllureValidationError(
                f"Attachments must be a list, got {type(attachments).__name__}", suggestions=[hint]
            )

        for i, att in enumerate(attachments):
            if not isinstance(att, dict):
                hint = generate_schema_hint(AttachmentStepDto)
                raise AllureValidationError(
                    f"Attachment at index {i} must be a dictionary, got {type(att).__name__}", suggestions=[hint]
                )
            # Must have either 'content' (base64) or 'url'
            if "content" not in att and "url" not in att:
                raise AllureValidationError(f"Attachment at index {i} must have either 'content' or 'url' key")
            # Must have 'name' for base64 content
            if "content" in att and "name" not in att:
                raise AllureValidationError(f"Attachment at index {i} with 'content' must also have 'name'")

    def _validate_custom_fields(self, custom_fields: dict[str, str | list[str]] | None) -> None:
        """Validate custom fields dictionary structure."""
        if custom_fields is None:
            return

        if not isinstance(custom_fields, dict):
            hint = generate_schema_hint(CustomFieldValueWithCfDto)
            raise AllureValidationError(
                f"Custom fields must be a dictionary, got {type(custom_fields).__name__}", suggestions=[hint]
            )

        for key, value in custom_fields.items():
            if not isinstance(key, str):
                raise AllureValidationError(f"Custom field key must be a string, got {type(key).__name__}")
            if not isinstance(value, (str, list)):
                raise AllureValidationError(
                    f"Custom field value for '{key}' must be a string or list of strings, got {type(value).__name__}"
                )
            if isinstance(value, list):
                for i, v in enumerate(value):
                    if not isinstance(v, str):
                        raise AllureValidationError(
                            f"Custom field '{key}' item {i} must be a string, got {type(v).__name__}"
                        )
            if not key.strip():
                raise AllureValidationError("Custom field key cannot be empty")

    @staticmethod
    def _suggest_field_names(missing: list[str], available: list[str]) -> list[str]:
        """Suggest close matches for missing custom field names."""
        if not available:
            return []
        suggestions: list[str] = []
        lower_map = {a.lower(): a for a in available}
        norm_map = {re.sub(r"\s+", "", a.lower()): a for a in available}
        for m in missing:
            lower = m.lower()
            norm = re.sub(r"\s+", "", lower)
            if lower in lower_map and lower_map[lower] != m:
                suggestions.append(f"Did you mean '{lower_map[lower]}' instead of '{m}'?")
                continue
            if norm in norm_map and norm_map[norm] != m:
                suggestions.append(f"Did you mean '{norm_map[norm]}' instead of '{m}'?")
                continue
            close = difflib.get_close_matches(m, available, n=1, cutoff=0.6)
            if close:
                suggestions.append(f"Did you mean '{close[0]}' instead of '{m}'?")
            else:
                close_lower = difflib.get_close_matches(lower, [a.lower() for a in available], n=1, cutoff=0.6)
                if close_lower:
                    original = lower_map.get(close_lower[0], close_lower[0])
                    suggestions.append(f"Did you mean '{original}' instead of '{m}'?")
        return suggestions

    def _validate_test_layer_id(self, test_layer_id: int | None) -> None:
        """Validate test layer ID format."""
        if test_layer_id is None:
            return
        if not isinstance(test_layer_id, int) or test_layer_id < 0:
            raise AllureValidationError("Test layer ID must be a positive integer or 0 (to unset)")

    def _format_available_layers(self, layers: list[TestLayerDto]) -> str:
        display_lines: list[str] = []
        for layer in layers[:10]:
            display_lines.append(f"ID: {layer.id}, Name: {layer.name}")
        if not display_lines:
            display_lines.append("(none)")
        return "\n".join(display_lines)

    async def _validate_test_layer_exists(self, test_layer_id: int, project_id: int) -> None:
        try:
            await self._test_layer_service.get_test_layer(test_layer_id)
        except AllureNotFoundError as e:
            layers = await self._test_layer_service.list_test_layers(page=0, size=100)
            available_layers = self._format_available_layers(layers)
            raise AllureValidationError(
                "\n".join(
                    [
                        f"Warning: Test layer ID {test_layer_id} does not exist in project {project_id}.",
                        "Test case update was not performed.",
                        "Available test layers (first 10):",
                        available_layers,
                        "Use list_test_layers(page=..., size=...) to see more.",
                        "To proceed without a test layer, omit test_layer_id.",
                    ]
                )
            ) from e
        except AllureAPIError as e:
            raise AllureValidationError(
                f"Unable to validate test layer ID {test_layer_id} for project {project_id}: {e}",
                suggestions=["Use list_test_layers to find valid IDs", "Check API connectivity and permissions"],
            ) from e

    async def _validate_test_layer(
        self,
        *,
        test_layer_id: int | None,
        test_layer_name: str | None,
    ) -> int | None:
        if test_layer_id is not None and test_layer_name is not None:
            raise AllureValidationError(
                "Provide only one of test_layer_id or test_layer_name (they are mutually exclusive)."
            )

        if test_layer_id is not None:
            self._validate_test_layer_id(test_layer_id)
            if test_layer_id == 0:
                return 0

            try:
                await self._test_layer_service.get_test_layer(test_layer_id)
            except AllureNotFoundError as e:
                layers = await self._test_layer_service.list_test_layers(page=0, size=100)
                available_layers = self._format_available_layers(layers)
                raise AllureValidationError(
                    "\n".join(
                        [
                            f"Warning: Test layer ID {test_layer_id} does not exist in project {self._project_id}.",
                            "Test case creation was not performed.",
                            "Available test layers (first 10):",
                            available_layers,
                            "Use list_test_layers(page=..., size=...) to see more.",
                            "To proceed without a test layer, omit test_layer_id/test_layer_name.",
                        ]
                    )
                ) from e
            except AllureAPIError as e:
                raise AllureValidationError(
                    f"Unable to validate test layer ID {test_layer_id} for project {self._project_id}: {e}",
                    suggestions=["Use list_test_layers to find valid IDs", "Check API connectivity and permissions"],
                ) from e
            return test_layer_id

        if test_layer_name is not None:
            layers = await self._test_layer_service.list_test_layers(page=0, size=100)
            matches = [layer for layer in layers if layer.name == test_layer_name]
            if len(matches) == 0:
                available_layers = self._format_available_layers(layers)
                raise AllureValidationError(
                    "\n".join(
                        [
                            f"Warning: Test layer name '{test_layer_name}' not found.",
                            "Test case creation was not performed.",
                            "Available test layers (first 10):",
                            available_layers,
                            "Use list_test_layers(page=..., size=...) to see more.",
                            "To proceed without a test layer, omit test_layer_id/test_layer_name.",
                        ]
                    )
                )
            if len(matches) > 1:
                match_lines = "\n".join([f"ID: {layer.id}, Name: {layer.name}" for layer in matches])
                raise AllureValidationError(
                    "\n".join(
                        [
                            f"Warning: Multiple test layers match name '{test_layer_name}'.",
                            "Test case creation was not performed.",
                            match_lines,
                            "Use test_layer_id to disambiguate.",
                        ]
                    )
                )
            return matches[0].id

        return None

    # ==========================================
    # DTO Building Methods
    # ==========================================

    def _build_tag_dtos(self, tags: list[str] | None) -> list[TestTagDto]:
        """Build validated TestTagDto list."""
        if not tags:
            return []

        tag_dtos = []
        for t in tags:
            try:
                tag_dtos.append(TestTagDto(name=t))
            except PydanticValidationError as e:
                hint = generate_schema_hint(TestTagDto)
                raise AllureValidationError(f"Invalid tag '{t}': {e}", suggestions=[hint]) from e
        return tag_dtos

    async def _get_resolved_custom_fields(self, project_id: int) -> dict[str, ResolvedCustomFieldInfo]:
        """Get or fetch custom field name-to-info mapping for a project."""
        if project_id in self._cf_cache:
            return self._cf_cache[project_id]
        return await self._fetch_resolved_custom_fields(project_id)

    async def refresh_resolved_custom_fields(self, project_id: int) -> dict[str, ResolvedCustomFieldInfo]:
        """Refresh cached custom field name-to-info mapping for a project."""
        if project_id in self._cf_cache:
            del self._cf_cache[project_id]
        return await self._fetch_resolved_custom_fields(project_id)

    async def _fetch_resolved_custom_fields(self, project_id: int) -> dict[str, ResolvedCustomFieldInfo]:
        # Use the client wrapper method for consistent error handling and response processing
        cfs = await self._client.get_custom_fields_with_values(project_id)
        logger.debug("Fetched %d custom fields for project %d", len(cfs), project_id)
        mapping: dict[str, ResolvedCustomFieldInfo] = {}
        for cf_with_values in cfs:
            if cf_with_values.custom_field and cf_with_values.custom_field.custom_field:
                inner_cf = cf_with_values.custom_field.custom_field
                if inner_cf.name and inner_cf.id:
                    values_list: list[str] = []
                    values_map: dict[str, int | None] = {}
                    if cf_with_values.values:
                        for v in cf_with_values.values:
                            if v.name:
                                values_list.append(v.name)
                                values_map[v.name] = v.id

                    project_cf_id = (
                        cf_with_values.custom_field.id
                        if cf_with_values.custom_field and cf_with_values.custom_field.id is not None
                        else inner_cf.id
                    )
                    if project_cf_id is None:
                        continue
                    mapping[inner_cf.name] = {
                        "id": inner_cf.id,
                        "project_cf_id": project_cf_id,
                        "required": bool(cf_with_values.custom_field.required)
                        if cf_with_values.custom_field
                        else False,
                        "single_select": bool(cf_with_values.custom_field.single_select)
                        if cf_with_values.custom_field
                        else None,
                        "values": values_list,
                        "values_map": values_map,
                    }
        self._cf_cache[project_id] = mapping
        return mapping

    def _normalize_custom_field_values_map(
        self,
        values: dict[str, str | list[str]],
        *,
        drop_empty: bool,
    ) -> dict[str, list[str]]:
        normalized: dict[str, list[str]] = {}
        for key, value in values.items():
            if value == "" or value == [] or value == "[]":
                if not drop_empty:
                    normalized[key] = []
                continue

            if isinstance(value, list):
                items = list(value)
            else:
                items = [value]

            items.sort()
            normalized[key] = items

        return normalized

    async def _build_custom_field_dtos(  # noqa: C901
        self,
        project_id: int,
        custom_fields: dict[str, str | list[str]],
        allow_new_values: bool = False,
    ) -> list[CustomFieldValueWithCfDto]:
        """Build DTOs for dedicated custom field endpoint with aggregated validation."""
        resolved_dtos: list[CustomFieldValueWithCfDto] = []
        project_cfs = await self._get_resolved_custom_fields(project_id)

        missing_fields: list[str] = []
        invalid_values: list[str] = []
        required_missing: list[str] = []
        single_select_errors: list[str] = []

        # Check for required fields (on update, we only check if they are being cleared)
        for cf_name, info in project_cfs.items():
            if info["required"] and cf_name in custom_fields:
                val = custom_fields[cf_name]
                if val == "" or val == [] or val == "[]":
                    required_missing.append(cf_name)

        for key, value in custom_fields.items():
            cf_info = project_cfs.get(key)
            if cf_info is None:
                missing_fields.append(key)
                continue

            cf_id = cf_info["project_cf_id"]  # Use project-scoped ID
            allowed_values = cf_info["values"]
            values_map = cf_info["values_map"]
            is_single_select = cf_info["single_select"]

            # Handle clearing logic: "[]" or empty string/list
            if value == "[]" or value == "" or value == []:
                continue

            # Normalize value to list
            input_values = [value] if isinstance(value, str) else value

            if is_single_select is True and len(input_values) > 1:
                single_select_errors.append(f"'{key}': multiple values provided for single-select field")
                continue

            final_values: list[CustomFieldValueDto] = []

            if allowed_values:
                invalid_for_field = False
                for v in input_values:
                    if v not in allowed_values:
                        if not allow_new_values:
                            invalid_values.append(f"'{key}': '{v}' (Allowed: {', '.join(allowed_values)})")
                            invalid_for_field = True
                            continue
                    vid = values_map.get(v)
                    if vid:
                        final_values.append(CustomFieldValueDto(id=vid))
                    else:
                        final_values.append(CustomFieldValueDto(name=v))
                if invalid_for_field:
                    continue
            else:
                # Field has no predefined values — refuse by default
                if not allow_new_values:
                    for v in input_values:
                        invalid_values.append(
                            f"'{key}': '{v}' (Field has no predefined values; "
                            f"use allow_new_values=True to create new values or "
                            f"create via create_custom_field_value first)"
                        )
                    continue
                for v in input_values:
                    vid = values_map.get(v)
                    if vid:
                        final_values.append(CustomFieldValueDto(id=vid))
                    else:
                        final_values.append(CustomFieldValueDto(name=v))

            for _ in final_values:
                resolved_dtos.append(
                    CustomFieldValueWithCfDto(custom_field=CustomFieldDto(id=cf_id), id=_.id, name=_.name)
                )

        logger.debug("Resolved CF DTOs for update: %s", [d.to_dict() for d in resolved_dtos])

        # Build aggregated error message
        errors: list[str] = []
        if missing_fields:
            available = sorted(project_cfs.keys())
            msg = f"Fields not found: {', '.join(missing_fields)}"
            if available:
                msg += f"\nAvailable fields: {', '.join(available)}"
            suggestions = self._suggest_field_names(missing_fields, available)
            if suggestions:
                msg += "\n" + "\n".join(suggestions)
            errors.append(msg)
        if invalid_values:
            errors.append(f"Invalid values: {'; '.join(invalid_values)}")
        if required_missing:
            suggestions = []
            for field_name in required_missing:
                field_info = project_cfs.get(field_name)
                if field_info is None:
                    continue
                allowed = field_info["values"]
                if allowed:
                    suggestions.append(f"- {field_name}: {', '.join(allowed)}")
            guidance = ["Required fields cannot be cleared: " + ", ".join(required_missing)]
            guidance.append("Use get_custom_fields to review valid values.")
            if suggestions:
                guidance.append("Allowed values:")
                guidance.extend(suggestions)
            errors.append("\n".join(guidance))
        if single_select_errors:
            errors.append(f"Single-select violations: {'; '.join(single_select_errors)}")

        if errors:
            raise AllureValidationError(
                "\n".join(errors) + "\n\nUsage Hint: Use get_custom_fields to see available fields and values. "
                "To create new values, pass allow_new_values=True or use create_custom_field_value first."
            )

        return resolved_dtos

    async def _build_custom_field_dtos_legacy(
        self,
        project_id: int,
        custom_fields: dict[str, str | list[str]],
        allow_new_values: bool = False,
    ) -> list[CustomFieldValueWithCfDto]:
        """Build flat DTOs for mixed update patch endpoint."""
        dtos: list[CustomFieldValueWithCfDto] = []
        structured = await self._build_custom_field_dtos(project_id, custom_fields, allow_new_values=allow_new_values)

        project_cfs = await self._get_resolved_custom_fields(project_id)

        for s_dto in structured:
            custom_field = s_dto.custom_field
            if custom_field is None or custom_field.id is None:
                continue
            fname = next((k for k, v in project_cfs.items() if v["project_cf_id"] == custom_field.id), None)
            fid = project_cfs[fname]["id"] if fname else custom_field.id

            # Clear indicator for merging logic in update_test_case
            if s_dto.id is None and s_dto.name is None:
                dtos.append(
                    CustomFieldValueWithCfDto(custom_field=CustomFieldDto(id=fid, name=fname), id=None, name=None)
                )
            else:
                dtos.append(
                    CustomFieldValueWithCfDto(
                        custom_field=CustomFieldDto(id=fid, name=fname), id=s_dto.id, name=s_dto.name
                    )
                )
        return dtos

    def _build_scenario_step_dto(
        self,
        test_case_id: int,
        body: str | None = None,
        attachment_id: int | None = None,
        shared_step_id: int | None = None,
        parent_id: int | None = None,
    ) -> ScenarioStepCreateDto:
        """Build and validate a ScenarioStepCreateDto."""
        try:
            return ScenarioStepCreateDto(
                test_case_id=test_case_id,
                body=body,
                attachment_id=attachment_id,
                shared_step_id=shared_step_id,
                parent_id=parent_id,
            )
        except PydanticValidationError as e:
            hint = generate_schema_hint(ScenarioStepCreateDto)
            raise AllureValidationError(f"Invalid scenario step data: {e}", suggestions=[hint]) from e

    # ==========================================
    # Step Creation Methods
    # ==========================================

    async def _add_steps(
        self,
        test_case_id: int,
        steps: list[dict[str, object]] | None,
        last_step_id: int | None,
    ) -> int | None:
        """Add steps to a test case using separate API calls.

        Uses the same step dict -> DTO builder and recursive creation as
        update_test_case, so nested steps and step attachments are created at
        every level.

        Args:
            test_case_id: Test case ID to add steps to.
            steps: List of step definitions.
            last_step_id: ID of the last created step (for ordering).

        Returns:
            The ID of the last created step, or None if no steps were created.
        """
        if not steps:
            return last_step_id

        step_dtos = await self._build_steps_dtos_from_list(test_case_id, steps)
        for step_dto in step_dtos:
            last_step_id = await self._recursive_add_step(test_case_id, step_dto, after_id=last_step_id)
        return last_step_id

    # ------------------------------------------------------------------
    # Snapshot helpers for scenario rollback
    # ------------------------------------------------------------------

    @staticmethod
    def _snapshot_step_dict(wrapper: SharedStepScenarioDtoStepsInner) -> dict[str, object] | None:
        """Convert a read-DTO step wrapper back to the ``{"action": ...}`` dict form."""
        inst = wrapper.actual_instance
        if inst is None:
            return None
        if isinstance(inst, SharedStepStepDto):
            return {"shared_step_id": inst.shared_step_id}
        if isinstance(inst, AttachmentStepDto):
            return {"attachment_id": inst.attachment_id, "name": getattr(inst, "name", None)}
        if isinstance(inst, ExpectedBodyStepDto):
            return {"action": inst.body or ""}
        if isinstance(inst, BodyStepDto):
            return TestCaseService._snapshot_body_step(inst)
        return None

    @staticmethod
    def _snapshot_body_step(inst: BodyStepDto) -> dict[str, object]:
        """Snapshot a BodyStepDto (with expected + nested children)."""
        d: dict[str, object] = {"action": inst.body or ""}
        expected = getattr(inst, "expected_result", None)
        if expected:
            d["expected"] = expected
        children = getattr(inst, "steps", None)
        if children:
            nested: list[dict[str, object]] = []
            for child in children:
                sd = TestCaseService._snapshot_step_dict(child)
                if sd is not None:
                    nested.append(sd)
            if nested:
                d["steps"] = nested
        return d

    @staticmethod
    def _snapshot_scenario_dicts(scenario: TestCaseScenarioV2Dto | None) -> list[dict[str, object]]:
        """Snapshot an entire scenario as a list of step dicts."""
        if scenario is None or not scenario.steps:
            return []
        out: list[dict[str, object]] = []
        for w in scenario.steps:
            sd = TestCaseService._snapshot_step_dict(w)
            if sd is not None:
                out.append(sd)
        return out

    async def _restore_scenario_from_snapshot(
        self,
        test_case_id: int,
        snapshot_dicts: list[dict[str, object]],
    ) -> None:
        """Best-effort restore of a scenario from a snapshot of step dicts."""
        if not snapshot_dicts:
            return
        # Separate body/shared steps from global attachment refs.
        body_dicts: list[dict[str, object]] = []
        attachment_refs: list[dict[str, object]] = []
        for sd in snapshot_dicts:
            if "attachment_id" in sd and "action" not in sd and "shared_step_id" not in sd:
                attachment_refs.append(sd)
            else:
                body_dicts.append(sd)
        # Rebuild write-DTOs via the same builder used for normal updates,
        # then re-create step by step.  Attachment refs from the old scenario
        # already have server-side attachment rows; re-create as attachment
        # steps directly so we don't need to re-upload content.
        dtos = await self._build_steps_dtos_from_list(test_case_id, body_dicts)
        # Append attachment DTOs
        for ref in attachment_refs:
            aid = ref.get("attachment_id")
            if isinstance(aid, int):
                dtos.append(
                    SharedStepScenarioDtoStepsInner(
                        actual_instance=AttachmentStepDtoWithName(
                            type="AttachmentStepDto",
                            attachment_id=aid,
                            name=ref.get("name"),
                        )
                    )
                )
        last_step_id: int | None = None
        for dto in dtos:
            last_step_id = await self._recursive_add_step(test_case_id, dto, after_id=last_step_id)

    async def _verify_scenario(
        self,
        test_case_id: int,
        expected_steps: list[SharedStepScenarioDtoStepsInner],
    ) -> None:
        """Read the scenario back and ensure it matches the request.

        If leftover top-level steps remain (e.g. the clear PATCH was a no-op
        on some API versions) we fall back to deleting them one by one.
        """
        if not expected_steps:
            return
        persisted = await self._client.get_test_case_scenario(test_case_id)
        expected_sigs, _ = self._scenario_change_signatures(TestCaseScenarioV2Dto(steps=expected_steps))
        persisted_sigs, _ = self._scenario_change_signatures(persisted)
        if persisted_sigs == expected_sigs:
            return
        # Mismatch — likely old steps still present alongside new ones.
        # Fall back: delete any persisted step whose signature is not in the
        # expected set (IDs stripped, so comparison is by content).
        expected_set = {str(s) for s in expected_sigs}
        for wrapper in list(persisted.steps or []):
            inst = wrapper.actual_instance
            if inst is None:
                continue
            sig = str(self._remove_scenario_ids(inst.model_dump(mode="json", exclude_none=True)))
            if sig not in expected_set:
                sid = getattr(inst, "id", None)
                if isinstance(sid, int):
                    try:
                        await self._client.delete_scenario_step(sid)
                    except Exception as del_err:
                        logger.warning("Fallback delete of stale step %s failed: %s", sid, del_err)
        # Re-read to confirm cleanup; if still mismatched, surface it.
        rechecked = await self._client.get_test_case_scenario(test_case_id)
        rechecked_sigs, _ = self._scenario_change_signatures(rechecked)
        if rechecked_sigs != expected_sigs:
            logger.warning(
                "Scenario verification mismatch for test_case %s: "
                "expected %d body steps, got %d after fallback cleanup",
                test_case_id,
                len(expected_sigs),
                len(rechecked_sigs),
            )

    async def _recreate_scenario(self, test_case_id: int, steps: list[SharedStepScenarioDtoStepsInner]) -> None:
        """Recreate the entire scenario step by step with rollback and verification."""
        # 1. Snapshot current scenario for rollback (as serialisable dicts).
        snapshot_dicts: list[dict[str, object]] = []
        try:
            _prev = await self._client.get_test_case_scenario(test_case_id)
            snapshot_dicts = self._snapshot_scenario_dicts(_prev)
        except Exception:  # noqa: S110 - snapshot is best-effort; proceed without rollback
            pass

        try:
            # 2. Clear existing scenario.
            await self._client.update_test_case(
                test_case_id, TestCasePatchV2Dto(scenario=TestCaseScenarioV2Dto(steps=[]))
            )

            # 3. Recursively add new steps.
            last_step_id: int | None = None
            for step in steps:
                last_step_id = await self._recursive_add_step(test_case_id, step, after_id=last_step_id)

            # 4. Verify persisted scenario matches the request.
            if steps:
                try:
                    await self._verify_scenario(test_case_id, steps)
                except Exception as verify_err:
                    logger.warning("Scenario verification failed for %s: %s", test_case_id, verify_err)

        except Exception as e:
            # Rollback: clear any partial progress and restore the snapshot.
            rollback_error: Exception | None = None
            if snapshot_dicts:
                try:
                    await self._client.update_test_case(
                        test_case_id, TestCasePatchV2Dto(scenario=TestCaseScenarioV2Dto(steps=[]))
                    )
                    await self._restore_scenario_from_snapshot(test_case_id, snapshot_dicts)
                except Exception as re:
                    rollback_error = re
                    logger.warning(
                        "Rollback failed during scenario recreation for %s. Partial data may persist. Error: %s",
                        test_case_id,
                        re,
                    )
            # Build an actionable error that always includes the snapshot.
            import json as _json

            snapshot_json = (
                _json.dumps(snapshot_dicts, ensure_ascii=False, indent=2)
                if snapshot_dicts
                else "(no previous steps to restore)"
            )
            if rollback_error:
                rollback_note = f" Rollback also failed: {rollback_error}."
            elif snapshot_dicts:
                rollback_note = " Previous steps were restored."
            else:
                rollback_note = ""
            raise AllureAPIError(
                f"Failed to recreate scenario for test case {test_case_id}: {e}. "
                f"The scenario was cleared and the error occurred before all new steps were applied."
                f"{rollback_note} Previous steps snapshot (use to restore manually if needed):\n{snapshot_json}"
            ) from e

    async def _recursive_add_step(
        self,
        test_case_id: int,
        step: SharedStepScenarioDtoStepsInner,
        parent_id: int | None = None,
        after_id: int | None = None,
    ) -> int | None:
        """Recursively add a step and its children."""
        if not step.actual_instance:
            return after_id

        instance = step.actual_instance
        created_id = None

        # Determine step type and create
        if isinstance(instance, BodyStepDto):
            expected_result = getattr(instance, "expected_result", None)
            step_dto = self._build_scenario_step_dto(test_case_id=test_case_id, body=instance.body, parent_id=parent_id)
            resp = await self._client.create_scenario_step(
                test_case_id=test_case_id,
                step=step_dto,
                after_id=after_id,
                with_expected_result=bool(expected_result),
            )
            created_id = resp.created_step_id

            if expected_result and created_id is not None and resp.scenario and resp.scenario.scenario_steps:
                step_info = resp.scenario.scenario_steps.get(str(created_id))
                if step_info and step_info.expected_result_id:
                    await self._client.create_scenario_step(
                        test_case_id=test_case_id,
                        step=self._build_scenario_step_dto(
                            test_case_id=test_case_id,
                            body=expected_result,
                            parent_id=step_info.expected_result_id,
                        ),
                        after_id=None,
                    )

            # Add children (steps may not be a defined field in generated DTO,
            # but we set it via model_construct)
            child_steps = getattr(instance, "steps", None)
            if child_steps:
                last_child_id = None
                for child in child_steps:
                    last_child_id = await self._recursive_add_step(
                        test_case_id, child, parent_id=created_id, after_id=last_child_id
                    )

        elif isinstance(instance, ExpectedBodyStepDto):
            step_dto = self._build_scenario_step_dto(test_case_id=test_case_id, body=instance.body, parent_id=parent_id)
            resp = await self._client.create_scenario_step(test_case_id=test_case_id, step=step_dto, after_id=after_id)
            created_id = resp.created_step_id

        elif isinstance(instance, AttachmentStepDto):
            step_dto = self._build_scenario_step_dto(
                test_case_id=test_case_id, attachment_id=instance.attachment_id, parent_id=parent_id
            )
            resp = await self._client.create_scenario_step(test_case_id=test_case_id, step=step_dto, after_id=after_id)
            created_id = resp.created_step_id

        elif isinstance(instance, SharedStepStepDto):
            step_dto = self._build_scenario_step_dto(
                test_case_id=test_case_id, shared_step_id=instance.shared_step_id, parent_id=parent_id
            )
            resp = await self._client.create_scenario_step(test_case_id=test_case_id, step=step_dto, after_id=after_id)
            created_id = resp.created_step_id

        return created_id if created_id else after_id

    async def _add_global_attachments(
        self,
        test_case_id: int,
        attachments: list[dict[str, str]] | None,
        last_step_id: int | None,
    ) -> None:
        """Add global attachments to a test case as attachment steps.

        Args:
            test_case_id: Test case ID to add attachments to.
            attachments: List of attachment definitions.
            last_step_id: ID of the last created step (for ordering).
        """
        if not attachments:
            return

        for attachment in attachments:
            attachment_row = await self._attachment_service.upload_attachment(test_case_id, attachment)
            attachment_step_dto = self._build_scenario_step_dto(
                test_case_id=test_case_id,
                attachment_id=attachment_row.id,
            )
            response = await self._client.create_scenario_step(
                test_case_id=test_case_id,
                step=attachment_step_dto,
                after_id=last_step_id,
            )
            last_step_id = response.created_step_id

    # ======================================================================
    # Upsert by external key (Story 13.2)
    # ======================================================================

    async def upsert_test_case(  # noqa: C901
        self,
        key: dict[str, str],
        name: str | None = None,
        description: str | None = None,
        precondition: str | None = None,
        expected_result: str | None = None,
        steps: list[dict[str, object]] | None = None,
        tags: list[str] | None = None,
        custom_fields: dict[str, str | list[str]] | None = None,
        allow_new_values: bool | None = None,
        test_layer_id: int | None = None,
        test_layer_name: str | None = None,
        status_id: int | None = None,
        workflow_id: int | None = None,
        links: list[dict[str, str]] | None = None,
        issues: list[str] | None = None,
        integration_id: int | None = None,
        integration_name: str | None = None,
        attachments: list[dict[str, str]] | None = None,
        automated: bool | None = None,
        on_possible_duplicate: str = "skip",
        confirm: bool = False,
    ) -> "TestCaseUpsertResult":
        """Idempotent upsert keyed on an external identifier.

        Discriminates the external key as either ``{"tag": "TC-XXX"}`` or
        ``{"custom_field": "External ID", "value": "..."}`` (exactly one).
        Searches via the existing AQL path, then does 0/1/>1 dispatch:
        - 0: create (or ``skipped_possible_duplicate`` when enabled and name-similar)
        - 1: minimal-diff update (unchanged when nothing differs)
        - >1: conflict (never writes)

        When ``confirm`` is False this is a preview — no writes are performed
        but action/id/changed_fields are computed from the minimal diff.
        """
        # ---- Validate key shape ----
        self._validate_upsert_key(key)

        if on_possible_duplicate not in ("skip", "create"):
            raise AllureValidationError(
                "on_possible_duplicate must be 'skip' or 'create'",
            )

        # Validate desired-state fields early (same rules as create/update)
        if name is not None:
            self._validate_name(name)
        if steps is not None:
            self._validate_steps(steps)
        if tags is not None:
            self._validate_tags(tags)
        if attachments is not None:
            self._validate_attachments(attachments)
        if custom_fields is not None:
            self._validate_custom_fields(custom_fields)
        if links is not None and not isinstance(links, list):
            raise AllureValidationError("links must be a list")

        # Also validate test_layer mutual exclusivity early
        if test_layer_id is not None and test_layer_name is not None:
            raise AllureValidationError(
                "Provide only one of test_layer_id or test_layer_name (they are mutually exclusive)."
            )

        # For custom_field key: verify field exists in project BEFORE any search/write
        is_tag_key = "tag" in key
        if not is_tag_key:
            custom_field_name: str = key["custom_field"]
            project_cfs = await self._get_resolved_custom_fields(self._project_id)
            if custom_field_name not in project_cfs:
                available = sorted(project_cfs.keys())
                suggestions = self._suggest_field_names([custom_field_name], available)
                msg = f"Custom field '{custom_field_name}' not found in project {self._project_id}."
                if available:
                    msg += f"\nAvailable custom fields: {', '.join(available)}"
                if suggestions:
                    msg += "\n" + "\n".join(suggestions)
                raise AllureValidationError(msg)

        # ---- Pre-validate all mutating inputs before any write (GH-520) ----
        # Resolve custom_fields when present
        if custom_fields is not None:
            await self._build_custom_field_dtos(
                self._project_id, custom_fields, allow_new_values=bool(allow_new_values)
            )
        # Resolve test_layer
        if test_layer_id is not None or test_layer_name is not None:
            await self._validate_test_layer(test_layer_id=test_layer_id, test_layer_name=test_layer_name)
        # Resolve integration/issues when needed
        if issues:
            current_project_id_for_issues = self._project_id
            # Issues validation (format) happens inside _build_issue_dtos
            await self._build_issue_dtos(
                issues,
                integration_id=integration_id,
                integration_name=integration_name,
                project_id=current_project_id_for_issues,
            )

        # ---- Search by key ----
        matching_ids = await self._find_test_cases_by_external_key(key)

        # ---- >1 match: conflict ----
        if len(matching_ids) > 1:
            sorted_ids = sorted(matching_ids)
            return TestCaseUpsertResult(
                action="conflict",
                id=None,
                ids=sorted_ids,
                changed_fields=[],
                name=None,
                url=None,
            )

        base_url = self._client.get_base_url()
        project_id = self._client.get_project()

        # ---- 1 match: minimal-diff update path ----
        if len(matching_ids) == 1:
            matched_id = matching_ids[0]
            # Fetch current persisted state
            current_case = await self.get_test_case(matched_id)
            current_scenario: TestCaseScenarioV2Dto | None = None
            if steps is not None:
                try:
                    current_scenario = await self._client.get_test_case_scenario(matched_id)
                except Exception:
                    current_scenario = None

            current_custom_fields: dict[str, str | list[str]] | None = None
            if custom_fields is not None:
                current_custom_fields = await self.get_test_case_custom_fields_values(matched_id)

            changed_fields = self._compute_upsert_changed_fields(
                current_case=current_case,
                current_scenario=current_scenario,
                current_custom_fields=current_custom_fields,
                desired_name=name,
                desired_description=description,
                desired_precondition=precondition,
                desired_expected_result=expected_result,
                desired_steps=steps,
                desired_tags=tags,
                desired_custom_fields=custom_fields,
                desired_links=links,
                desired_status_id=status_id,
                desired_workflow_id=workflow_id,
                desired_test_layer_id=test_layer_id,
                desired_test_layer_name=test_layer_name,
                desired_automated=automated,
                desired_attachments=attachments,
            )

            if not changed_fields:
                if issues:
                    # Issues are append-only — check if any desired issue is not yet linked
                    existing_issue_pairs = {
                        (i.name.upper(), i.integration_id)
                        for i in (getattr(current_case, "issues", None) or [])
                        if getattr(i, "name", None)
                    }
                    pending_dtos = await self._build_issue_dtos(
                        issues, integration_id=integration_id, integration_name=integration_name, project_id=project_id
                    )
                    desired_pairs = {(d.name or "", d.integration_id) for d in pending_dtos}
                    if desired_pairs - existing_issue_pairs:
                        changed_fields = ["issues"]
                if not changed_fields:
                    url = self._build_test_case_url(base_url, project_id, matched_id)
                    return TestCaseUpsertResult(
                        action="unchanged",
                        id=matched_id,
                        ids=None,
                        changed_fields=[],
                        name=getattr(current_case, "name", None),
                        url=url,
                    )

            # Preview: no write
            if not confirm:
                url = self._build_test_case_url(base_url, project_id, matched_id)
                return TestCaseUpsertResult(
                    action="updated",
                    id=matched_id,
                    ids=None,
                    changed_fields=changed_fields,
                    name=getattr(current_case, "name", None),
                    url=url,
                )

            # Write: minimal-diff update via existing helpers
            await self._apply_upsert_updates(
                test_case_id=matched_id,
                current_case=current_case,
                changed_fields=changed_fields,
                desired_name=name,
                desired_description=description,
                desired_precondition=precondition,
                desired_expected_result=expected_result,
                desired_steps=steps,
                desired_tags=tags,
                desired_custom_fields=custom_fields,
                desired_allow_new_values=allow_new_values,
                desired_links=links,
                desired_status_id=status_id,
                desired_workflow_id=workflow_id,
                desired_test_layer_id=test_layer_id,
                desired_test_layer_name=test_layer_name,
                desired_automated=automated,
                desired_issues=issues,
                desired_integration_id=integration_id,
                desired_integration_name=integration_name,
                desired_attachments=attachments,
            )
            # Fetch updated case for URL/name
            updated_case = await self.get_test_case(matched_id)
            url = self._build_test_case_url(base_url, project_id, matched_id)
            return TestCaseUpsertResult(
                action="updated",
                id=matched_id,
                ids=None,
                changed_fields=changed_fields,
                name=getattr(updated_case, "name", None) or getattr(current_case, "name", None),
                url=url,
            )

        # ---- 0 matches: possible_duplicate guard then create ----
        # possible_duplicate: search for name-similar cases without the key
        if on_possible_duplicate == "skip" and name is not None:
            dup_ids = await self._find_possible_duplicates(name, existing_key=key)
            if dup_ids:
                return TestCaseUpsertResult(
                    action="skipped_possible_duplicate",
                    id=None,
                    ids=sorted(dup_ids),
                    changed_fields=[],
                    name=None,
                    url=None,
                )

        # Preview when 0 matches and not skipped
        if not confirm:
            # changed_fields for preview-create = what would be written
            preview_fields = self._collect_supplied_field_names(
                name=name,
                description=description,
                precondition=precondition,
                expected_result=expected_result,
                steps=steps,
                tags=tags,
                custom_fields=custom_fields,
                links=links,
                status_id=status_id,
                workflow_id=workflow_id,
                test_layer_id=test_layer_id,
                test_layer_name=test_layer_name,
                automated=automated,
                issues=issues,
                attachments=attachments,
            )
            return TestCaseUpsertResult(
                action="created",
                id=None,
                ids=None,
                changed_fields=preview_fields,
                name=name,
                url=None,
            )

        # Write: delegate to create_test_case with only supplied fields
        # Ensure tag key is included in tags when matching by tag
        create_tags = tags
        if is_tag_key:
            key_tag = key["tag"]
            if create_tags is None:
                create_tags = [key_tag]
            elif key_tag not in create_tags:
                create_tags = [*create_tags, key_tag]

        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise AllureValidationError(
                "Test case name is required when creating a new case via upsert (no match for key)."
            )
        created = await self.create_test_case(
            name=name or "Untitled",  # NameError already raised if blank/None passed explicitly
            description=description,
            steps=steps,
            tags=create_tags,
            attachments=attachments,
            custom_fields=custom_fields,
            allow_new_values=bool(allow_new_values),
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
            issues=issues,
            integration_id=integration_id,
            integration_name=integration_name,
            precondition=precondition,
            expected_result=expected_result,
            links=links,
        )
        new_id = getattr(created, "id", None)
        url = self._build_test_case_url(base_url, project_id, new_id) if isinstance(new_id, int) else None
        written_fields = self._collect_supplied_field_names(
            name=name,
            description=description,
            precondition=precondition,
            expected_result=expected_result,
            steps=steps,
            tags=create_tags,
            custom_fields=custom_fields,
            links=links,
            status_id=status_id,
            workflow_id=workflow_id,
            test_layer_id=test_layer_id,
            test_layer_name=test_layer_name,
            automated=automated,
            issues=issues,
            attachments=attachments,
        )
        return TestCaseUpsertResult(
            action="created",
            id=new_id if isinstance(new_id, int) else None,
            ids=None,
            changed_fields=written_fields,
            name=getattr(created, "name", None),
            url=url,
        )

    # ---- Upsert helpers ----

    def _validate_upsert_key(self, key: object) -> None:
        if not isinstance(key, dict):
            raise AllureValidationError(
                "key must be a dict with exactly one form: "
                '{"tag": "TC-XXX"} or {"custom_field": "External ID", "value": "..."}'
            )
        has_tag = "tag" in key
        has_cf = "custom_field" in key or "customField" in key
        if has_tag == has_cf:
            raise AllureValidationError(
                'key must contain exactly one form: either {"tag": "..."} or {"custom_field": "...", "value": "..."}.'
            )
        if has_tag:
            tag_val = key.get("tag")
            if not isinstance(tag_val, str) or not tag_val.strip():
                raise AllureValidationError("key.tag must be a non-empty string")
            if len(key) != 1:
                raise AllureValidationError("key with 'tag' must contain only the 'tag' entry")
        else:
            cf_name = key.get("custom_field", key.get("customField"))
            cf_value = key.get("value")
            if not isinstance(cf_name, str) or not cf_name.strip():
                raise AllureValidationError("key.custom_field must be a non-empty string")
            if not isinstance(cf_value, str) or not cf_value.strip():
                raise AllureValidationError("key.value must be a non-empty string")
            extra = set(key.keys()) - {"custom_field", "customField", "value"}
            if extra:
                raise AllureValidationError(
                    f"key with custom_field must contain only custom_field and value; extra keys: {extra}"
                )

    async def _find_test_cases_by_external_key(self, key: dict[str, str]) -> list[int]:
        """Search for cases carrying the external key via the existing AQL path."""
        from src.utils.aql import quote_aql_string

        if "tag" in key:
            tag_val: str = key["tag"]
            aql = f'tag = "{quote_aql_string(tag_val)}"'
        else:
            cf_name = key.get("custom_field", key.get("customField"))
            cf_value = key.get("value")
            if not isinstance(cf_name, str) or not isinstance(cf_value, str):
                raise AllureValidationError("Invalid custom_field key: custom_field and value must be strings")
            # Custom field AQL: cf["Field Name"] = "value"
            aql = f'cf["{quote_aql_string(cf_name)}"] = "{quote_aql_string(cf_value)}"'

        # Paginate to collect all matches for conflict detection
        ids: list[int] = []
        page = 0
        while True:
            result = await self._client.search_test_cases_aql(project_id=self._project_id, rql=aql, page=page, size=100)
            rows = result.content or []
            for row in rows:
                row_id = getattr(row, "id", None)
                if isinstance(row_id, int):
                    ids.append(row_id)
            if len(rows) < 100:
                break
            page += 1
            if page > 50:
                break
        return ids

    async def _find_possible_duplicates(self, name: str, existing_key: dict[str, str]) -> list[int]:
        """Simple word-overlap heuristic for #516 possible_duplicate guard.

        Searches for cases whose name shares significant word overlap with *name*
        and do NOT carry the external key.
        """
        # Require name words of length >=3 to participate
        words = [w.lower() for w in re.findall(r"[\w\-]+", name) if len(w) >= 3]
        if len(words) < 2:
            return []
        # Search by first significant word to avoid broad pagination
        primary = words[0]
        try:
            result = await self._client.list_test_cases(project_id=self._project_id, page=0, size=50, search=primary)
        except Exception:
            return []
        rows = result.content or []
        candidates: list[int] = []
        name_words = set(words)
        for row in rows:
            row_name = getattr(row, "name", None) or ""
            row_id = getattr(row, "id", None)
            if not isinstance(row_id, int):
                continue
            row_words = {w.lower() for w in re.findall(r"[\w\-]+", row_name) if len(w) >= 3}
            if not row_words:
                continue
            overlap = len(name_words & row_words)
            # At least half of the words overlap (min 2 words)
            threshold = max(2, len(name_words) // 2)
            if overlap >= threshold:
                # Check this candidate doesn't already carry the key
                row_tags = [getattr(t, "name", None) for t in (getattr(row, "tags", None) or [])]
                if "tag" in existing_key and existing_key["tag"] in row_tags:
                    continue
                candidates.append(row_id)
        return candidates

    def _build_test_case_url(self, base_url: str, project_id: int, test_case_id: object) -> str | None:
        if not isinstance(test_case_id, int):
            return None
        try:
            from src.utils.links import test_case_url

            return test_case_url(base_url, project_id, test_case_id)
        except Exception:
            return None

    def _collect_supplied_field_names(  # noqa: C901
        self,
        name: str | None = None,
        description: str | None = None,
        precondition: str | None = None,
        expected_result: str | None = None,
        steps: list[dict[str, object]] | None = None,
        tags: list[str] | None = None,
        custom_fields: dict[str, str | list[str]] | None = None,
        links: list[dict[str, str]] | None = None,
        status_id: int | None = None,
        workflow_id: int | None = None,
        test_layer_id: int | None = None,
        test_layer_name: str | None = None,
        automated: bool | None = None,
        issues: list[str] | None = None,
        attachments: list[dict[str, str]] | None = None,
    ) -> list[str]:
        fields: list[str] = []
        if name is not None:
            fields.append("name")
        if description is not None:
            fields.append("description")
        if precondition is not None:
            fields.append("precondition")
        if expected_result is not None:
            fields.append("expected_result")
        if steps is not None:
            fields.append("steps")
        if tags is not None:
            fields.append("tags")
        if custom_fields is not None:
            fields.append("custom_fields")
        if links is not None:
            fields.append("links")
        if status_id is not None:
            fields.append("status")
        if workflow_id is not None:
            fields.append("workflow")
        if test_layer_id is not None or test_layer_name is not None:
            fields.append("test_layer")
        if automated is not None:
            fields.append("automated")
        if issues is not None:
            fields.append("issues")
        if attachments is not None:
            fields.append("attachments")
        return fields

    def _compute_upsert_changed_fields(  # noqa: C901
        self,
        current_case: object,
        current_scenario: TestCaseScenarioV2Dto | None,
        current_custom_fields: dict[str, str | list[str]] | None,
        desired_name: str | None,
        desired_description: object,
        desired_precondition: object,
        desired_expected_result: object,
        desired_steps: list[dict[str, object]] | None,
        desired_tags: list[str] | None,
        desired_custom_fields: dict[str, str | list[str]] | None,
        desired_links: list[dict[str, str]] | None,
        desired_status_id: int | None,
        desired_workflow_id: int | None,
        desired_test_layer_id: int | None,
        desired_test_layer_name: str | None,
        desired_automated: bool | None,
        desired_attachments: list[dict[str, str]] | None = None,
    ) -> list[str]:
        """Compare only supplied fields (omitted/null = not compared) and return differing field names."""
        changed: list[str] = []
        # Scalar fields: None means omitted -> not compared; "" means explicit clear -> compare
        if desired_name is not None and desired_name != getattr(current_case, "name", None):
            changed.append("name")
        if desired_description is not None:
            current_desc = getattr(current_case, "description", None) or ""
            desired_desc_norm = desired_description if isinstance(desired_description, str) else ""
            if desired_desc_norm != (current_desc or ""):
                changed.append("description")
        if desired_precondition is not None:
            current_pre = getattr(current_case, "precondition", None) or ""
            desired_pre_norm = desired_precondition if isinstance(desired_precondition, str) else ""
            if desired_pre_norm != (current_pre or ""):
                changed.append("precondition")
        if desired_expected_result is not None:
            current_exp = getattr(current_case, "expected_result", None)
            if current_exp is None:
                current_exp = getattr(current_case, "expectedResult", None)
            current_exp_norm = current_exp or ""
            desired_exp_norm = desired_expected_result if isinstance(desired_expected_result, str) else ""
            if desired_exp_norm != (current_exp_norm or ""):
                changed.append("expected_result")
        if desired_automated is not None:
            if desired_automated != getattr(current_case, "automated", None):
                changed.append("automated")
        # Tags: compare sorted
        if desired_tags is not None:
            current_tags = sorted(
                t.name for t in (getattr(current_case, "tags", None) or []) if getattr(t, "name", None)
            )
            if sorted(desired_tags) != current_tags:
                changed.append("tags")
        # Links: use normalize_links helper
        if desired_links is not None:
            current_links = normalize_links(getattr(current_case, "links", None) or [])
            desired_links_norm = normalize_links(desired_links)
            if desired_links_norm != current_links:
                changed.append("links")
        # Status / workflow: compare IDs
        if desired_status_id is not None:
            current_status_id = getattr(getattr(current_case, "status", None), "id", None)
            if desired_status_id != current_status_id:
                changed.append("status")
        if desired_workflow_id is not None:
            current_workflow_id = getattr(getattr(current_case, "workflow", None), "id", None)
            if desired_workflow_id != current_workflow_id:
                changed.append("workflow")
        # Test layer: name resolution was validated; compare desired_test_layer_id when provided
        if desired_test_layer_id is not None or desired_test_layer_name is not None:
            current_layer_id = getattr(getattr(current_case, "test_layer", None), "id", None)
            if current_layer_id is None:
                current_layer_id = getattr(getattr(current_case, "testLayer", None), "id", None)
            # For name-based desire, we already validated it resolves to some ID — mark as changed
            # if IDs differ or if we can't compare IDs (name desire + different layer present)
            if desired_test_layer_id is not None:
                if desired_test_layer_id != current_layer_id:
                    changed.append("test_layer")
            else:
                # desired_test_layer_name case — consider changed if current layer exists and name differs
                # Simplest: mark changed; the write will be idempotent
                current_layer_name = getattr(getattr(current_case, "test_layer", None), "name", None)
                if current_layer_name is None:
                    current_layer_name = getattr(getattr(current_case, "testLayer", None), "name", None)
                if desired_test_layer_name != (current_layer_name or ""):
                    changed.append("test_layer")
        # Custom fields: compare normalized maps (only supplied field names)
        if desired_custom_fields is not None and current_custom_fields is not None:
            current_norm = self._normalize_custom_field_values_map(current_custom_fields, drop_empty=False)
            desired_norm = self._normalize_custom_field_values_map(desired_custom_fields, drop_empty=False)
            # Only compare keys that are in desired_custom_fields
            diff_found = False
            for k in desired_custom_fields.keys():
                cv = current_norm.get(k)
                dv = desired_norm.get(k)
                # For custom fields, an empty list in desired_norm means explicit clear -> compare
                if cv != dv:
                    diff_found = True
                    break
            if diff_found:
                changed.append("custom_fields")
        elif desired_custom_fields is not None:
            # No current CF snapshot (shouldn't happen in 1-match path with CF supplied, but be safe)
            changed.append("custom_fields")
        # Steps: compare via scenario signatures when supplied
        if desired_steps is not None:
            if current_scenario is not None:
                desired_sigs, _ = self._desired_steps_signatures(desired_steps)
                current_step_sigs, _ = self._scenario_change_signatures(current_scenario)
                if desired_sigs != current_step_sigs:
                    changed.append("steps")
            else:
                # No current scenario to compare — consider changed if steps non-empty
                if desired_steps:
                    changed.append("steps")
        # Attachments: compare via attachment signatures when supplied
        if desired_attachments is not None:
            if current_scenario is not None:
                _, current_attachment_sigs = self._scenario_change_signatures(current_scenario)
                # Desired attachments have no server ids — compare by normalized payload
                desired_attachment_sigs = [self._remove_scenario_ids(a) for a in desired_attachments]
                if desired_attachment_sigs != current_attachment_sigs:
                    changed.append("attachments")
            elif desired_attachments:
                changed.append("attachments")
        return changed

    def _desired_steps_signatures(self, desired_steps: list[dict[str, object]]) -> tuple[list[object], list[object]]:
        """Build normalized signatures for the desired step list (same normalisation as scenario)."""
        # Convert desired_steps to the same dict shape as _scenario_change_signatures would see
        wrappers: list[dict[str, object]] = []
        for step in desired_steps:
            action = step.get("action", "")
            expected = step.get("expected", "")
            nested = step.get("steps")
            d: dict[str, object] = {"type": "BodyStepDto", "body": action}
            if expected:
                d["expected_result"] = expected
            if isinstance(nested, list) and nested:
                child_sigs, _ = self._desired_steps_signatures(nested)
                d["steps"] = child_sigs
            wrappers.append(d)
        # Normalize through _remove_scenario_ids for consistent comparison
        normalized = [self._remove_scenario_ids(w) for w in wrappers]
        return normalized, []

    async def _apply_upsert_updates(  # noqa: C901
        self,
        test_case_id: int,
        current_case: object,
        changed_fields: list[str],
        desired_name: str | None,
        desired_description: str | None,
        desired_precondition: str | None,
        desired_expected_result: str | None,
        desired_steps: list[dict[str, object]] | None,
        desired_tags: list[str] | None,
        desired_custom_fields: dict[str, str | list[str]] | None,
        desired_allow_new_values: bool | None,
        desired_links: list[dict[str, str]] | None,
        desired_status_id: int | None,
        desired_workflow_id: int | None,
        desired_test_layer_id: int | None,
        desired_test_layer_name: str | None,
        desired_automated: bool | None,
        desired_issues: list[str] | None,
        desired_integration_id: int | None,
        desired_integration_name: str | None,
        desired_attachments: list[dict[str, str]] | None,
    ) -> tuple[dict[str, object], object]:
        """Build a TestCaseUpdate for only the changed fields and apply it."""
        update_kwargs: dict[str, object] = {}
        if "name" in changed_fields and desired_name is not None:
            update_kwargs["name"] = desired_name
        if "description" in changed_fields and desired_description is not None:
            update_kwargs["description"] = desired_description
        if "precondition" in changed_fields and desired_precondition is not None:
            update_kwargs["precondition"] = desired_precondition
        if "expected_result" in changed_fields and desired_expected_result is not None:
            update_kwargs["expected_result"] = desired_expected_result
        if "automated" in changed_fields and desired_automated is not None:
            update_kwargs["automated"] = desired_automated
        if "tags" in changed_fields and desired_tags is not None:
            update_kwargs["tags"] = desired_tags
        if "links" in changed_fields and desired_links is not None:
            update_kwargs["links"] = desired_links
        if "status" in changed_fields and desired_status_id is not None:
            update_kwargs["status_id"] = desired_status_id
        if "workflow" in changed_fields and desired_workflow_id is not None:
            update_kwargs["workflow_id"] = desired_workflow_id
        if "test_layer" in changed_fields:
            if desired_test_layer_id is not None:
                update_kwargs["test_layer_id"] = desired_test_layer_id
            if desired_test_layer_name is not None:
                update_kwargs["test_layer_name"] = desired_test_layer_name
        if "custom_fields" in changed_fields and desired_custom_fields is not None:
            update_kwargs["custom_fields"] = desired_custom_fields
            if desired_allow_new_values is not None:
                update_kwargs["allow_new_values"] = desired_allow_new_values
        if "steps" in changed_fields and desired_steps is not None:
            update_kwargs["steps"] = desired_steps
        if "attachments" in changed_fields and desired_attachments is not None:
            update_kwargs["attachments"] = desired_attachments
        # Issues are handled separately by add_issues_to_test_case (append-only)
        # but we include them via TestCaseUpdate.issues for the existing update_test_case path
        if desired_issues is not None and "issues" in changed_fields:
            update_kwargs["issues"] = desired_issues
            if desired_integration_id is not None:
                update_kwargs["integration_id"] = desired_integration_id
            if desired_integration_name is not None:
                update_kwargs["integration_name"] = desired_integration_name

        update_data = TestCaseUpdate(**update_kwargs)  # type: ignore[arg-type]
        await self.update_test_case(test_case_id, update_data)
        return update_kwargs, current_case
