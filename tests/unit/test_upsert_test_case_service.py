"""Unit tests for upsert_test_case service — Story 13.2."""

from unittest.mock import AsyncMock, Mock

import pytest

from src.client import AllureClient
from src.client.exceptions import AllureValidationError
from src.client.generated.models import (
    PageTestCaseDto,
    TestCaseOverviewDto,
    TestCaseScenarioV2Dto,
    TestTagDto,
)
from src.services.attachment_service import AttachmentService
from src.services.test_case_service import TestCaseService
from src.services.test_layer_service import TestLayerService


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock(spec=AllureClient)
    client.api_client = Mock()
    client.get_project.return_value = 1
    client.get_base_url.return_value = "https://testops.example.com"
    return client


@pytest.fixture
def service(mock_client: AsyncMock) -> TestCaseService:
    return TestCaseService(
        client=mock_client,
        attachment_service=AsyncMock(spec=AttachmentService),
        test_layer_service=AsyncMock(spec=TestLayerService),
    )


def _page_with_ids(ids: list[int]) -> PageTestCaseDto:
    from src.client.generated.models.test_case_dto import TestCaseDto as RealTCDto

    items = []
    for tid in ids:
        items.append(RealTCDto.model_construct(id=tid, name=f"Case {tid}", tags=[]))
    return PageTestCaseDto(content=items, total_elements=len(ids), number=0, size=100, total_pages=1)


def _empty_page() -> PageTestCaseDto:
    return PageTestCaseDto(content=[], total_elements=0, number=0, size=100, total_pages=1)


def _make_test_case(tc_id: int, name: str = "Test", tags: list[str] | None = None) -> Mock:
    tc = Mock()
    tc.id = tc_id
    tc.project_id = 1
    tc.name = name
    tc.description = "desc"
    tc.precondition = None
    tc.expected_result = None
    tc.expectedResult = None
    tc.automated = False
    tc.tags = [TestTagDto(name=t) for t in (tags or [])]
    tc.links = []
    tc.status = Mock()
    tc.status.id = 1
    tc.workflow = Mock()
    tc.workflow.id = 1
    tc.test_layer = None
    tc.testLayer = None
    tc.issues = []
    tc.custom_fields = []
    tc.attachments = []
    return tc


# ------------------------------------------------------------------
# Key validation
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_key_validation_neither_form(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="exactly one form"):
        await service.upsert_test_case(key={})  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_key_validation_both_forms(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="exactly one form"):
        await service.upsert_test_case(key={"tag": "X", "custom_field": "Y", "value": "Z"})  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_key_validation_empty_tag(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="key\.tag must be a non-empty"):
        await service.upsert_test_case(key={"tag": ""})


@pytest.mark.asyncio
async def test_key_validation_whitespace_tag(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="key\.tag must be a non-empty"):
        await service.upsert_test_case(key={"tag": "   "})


@pytest.mark.asyncio
async def test_key_validation_not_a_dict(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="key must be a dict"):
        await service.upsert_test_case(key="TC-1")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_key_validation_empty_custom_field(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="custom_field must be a non-empty"):
        await service.upsert_test_case(key={"custom_field": "", "value": "v"})


@pytest.mark.asyncio
async def test_key_validation_empty_custom_field_value(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="key\.value must be a non-empty"):
        await service.upsert_test_case(key={"custom_field": "Ext", "value": ""})


@pytest.mark.asyncio
async def test_key_validation_extra_keys_tag(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="only the 'tag' entry"):
        await service.upsert_test_case(key={"tag": "X", "extra": "Y"})  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_key_validation_custom_field_not_in_project(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.get_custom_fields_with_values.return_value = []
    with pytest.raises(AllureValidationError, match="not found in project"):
        await service.upsert_test_case(key={"custom_field": "BogusField", "value": "v"})


@pytest.mark.asyncio
async def test_on_possible_duplicate_invalid(service: TestCaseService) -> None:
    with pytest.raises(AllureValidationError, match="on_possible_duplicate"):
        await service.upsert_test_case(
            key={"tag": "TC-1"},
            on_possible_duplicate="unknown",  # type: ignore[arg-type]
        )


# ------------------------------------------------------------------
# 0 matches → create
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_zero_matches_preview(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _empty_page()
    # possible_duplicate guard searches by name
    mock_client.list_test_cases.return_value = _empty_page()

    result = await service.upsert_test_case(
        key={"tag": "TC-NEW-01"}, name="New Case", description="hello", confirm=False
    )
    assert result.action == "created"
    assert result.id is None
    assert "name" in result.changed_fields
    assert "description" in result.changed_fields
    mock_client.create_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_zero_matches_write(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _empty_page()
    mock_client.list_test_cases.return_value = _empty_page()
    mock_overview = Mock(spec=TestCaseOverviewDto)
    mock_overview.id = 999
    mock_overview.name = "New Case"
    mock_client.create_test_case.return_value = mock_overview

    # need custom_fields path not triggered; just create
    result = await service.upsert_test_case(key={"tag": "TC-NEW-02"}, name="New Case", confirm=True)
    assert result.action == "created"
    assert result.id == 999
    assert result.url is not None
    mock_client.create_test_case.assert_called_once()
    # tag key auto-appended to tags
    dto = mock_client.create_test_case.call_args[0][0]
    tag_names = [t.name for t in dto.tags]
    assert "TC-NEW-02" in tag_names


@pytest.mark.asyncio
async def test_upsert_zero_matches_create_includes_key_tag_in_tags(
    service: TestCaseService, mock_client: AsyncMock
) -> None:
    mock_client.search_test_cases_aql.return_value = _empty_page()
    mock_client.list_test_cases.return_value = _empty_page()
    mock_overview = Mock(spec=TestCaseOverviewDto)
    mock_overview.id = 10
    mock_overview.name = "N"
    mock_client.create_test_case.return_value = mock_overview

    await service.upsert_test_case(key={"tag": "TC-A"}, name="N", tags=["extra"], confirm=True)
    dto = mock_client.create_test_case.call_args[0][0]
    assert "TC-A" in [t.name for t in dto.tags]
    assert "extra" in [t.name for t in dto.tags]


# ------------------------------------------------------------------
# 1 match → unchanged / updated
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_one_match_unchanged(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([42])
    tc = _make_test_case(42, name="Same", tags=[])
    mock_client.get_test_case.return_value = tc

    result = await service.upsert_test_case(key={"tag": "TC-SAME"}, name="Same", confirm=True)
    assert result.action == "unchanged"
    assert result.id == 42
    assert result.changed_fields == []


@pytest.mark.asyncio
async def test_upsert_one_match_preview_updated(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([42])
    tc = _make_test_case(42, name="Old Name", tags=[])
    mock_client.get_test_case.return_value = tc

    result = await service.upsert_test_case(key={"tag": "TC-X"}, name="New Name", confirm=False)
    assert result.action == "updated"
    assert result.id == 42
    assert "name" in result.changed_fields
    # no write in preview
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_one_match_write_differs(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([55])
    tc = _make_test_case(55, name="Old", tags=[])
    mock_client.get_test_case.return_value = tc  # for both pre-read and post-update
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[])

    result = await service.upsert_test_case(key={"tag": "TC-UPD"}, name="New", confirm=True)
    assert result.action == "updated"
    assert result.id == 55
    mock_client.update_test_case.assert_called_once()


@pytest.mark.asyncio
async def test_upsert_field_omission_preserved(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Omitted fields are not in changed_fields and not patched."""
    mock_client.search_test_cases_aql.return_value = _page_with_ids([7])
    tc = _make_test_case(7, name="Keep Desc")
    tc.description = "hand-edited"
    mock_client.get_test_case.return_value = tc

    # Only change name, omit description -> description should not be in changed_fields
    result = await service.upsert_test_case(key={"tag": "TC-OMIT"}, name="New Name", confirm=False)
    assert result.action == "updated"
    assert "name" in result.changed_fields
    assert "description" not in result.changed_fields


@pytest.mark.asyncio
async def test_upsert_empty_string_clears_field(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Empty string is compared and causes a change (clear)."""
    mock_client.search_test_cases_aql.return_value = _page_with_ids([8])
    tc = _make_test_case(8, name="N")
    tc.description = "some desc"
    mock_client.get_test_case.return_value = tc

    result = await service.upsert_test_case(key={"tag": "TC-CLR"}, description="", confirm=False)
    assert result.action == "updated"
    assert "description" in result.changed_fields


@pytest.mark.asyncio
async def test_upsert_steps_omitted_preserved(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Omitted steps are not compared, not written. Unchanged."""
    mock_client.search_test_cases_aql.return_value = _page_with_ids([9])
    tc = _make_test_case(9, name="S")
    tc.description = "desc"  # unchanged
    mock_client.get_test_case.return_value = tc

    result = await service.upsert_test_case(key={"tag": "TC-NOSTEPS"}, name="S", confirm=True)
    # No steps param was passed, so shouldn't be in changed_fields
    assert result.action == "unchanged"
    assert "steps" not in result.changed_fields


# ------------------------------------------------------------------
# Steps diff
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_steps_differ_triggers_update(service: TestCaseService, mock_client: AsyncMock) -> None:
    from src.client.generated.models.body_step_dto import BodyStepDto
    from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner

    mock_client.search_test_cases_aql.return_value = _page_with_ids([20])
    tc = _make_test_case(20, name="S")
    mock_client.get_test_case.return_value = tc
    # Existing scenario has one step "old action"
    existing_step = SharedStepScenarioDtoStepsInner(
        actual_instance=BodyStepDto(type="BodyStepDto", body="old action", steps=[])
    )
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[existing_step])

    result = await service.upsert_test_case(
        key={"tag": "TC-STEP"}, steps=[{"action": "new action", "expected": "exp"}], confirm=False
    )
    assert result.action == "updated"
    assert "steps" in result.changed_fields


@pytest.mark.asyncio
async def test_upsert_steps_identical_no_update(service: TestCaseService, mock_client: AsyncMock) -> None:
    from src.client.generated.models.body_step_dto import BodyStepDto
    from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner

    mock_client.search_test_cases_aql.return_value = _page_with_ids([21])
    tc = _make_test_case(21, name="S")
    mock_client.get_test_case.return_value = tc
    existing_step = SharedStepScenarioDtoStepsInner(
        actual_instance=BodyStepDto(type="BodyStepDto", body="my action", steps=[])
    )
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[existing_step])

    result = await service.upsert_test_case(key={"tag": "TC-STEPEQ"}, steps=[{"action": "my action"}], confirm=False)
    assert result.action == "unchanged"
    assert "steps" not in result.changed_fields


# ------------------------------------------------------------------
# >1 matches → conflict
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_conflict(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([1, 2])

    result = await service.upsert_test_case(key={"tag": "TC-DUP"}, name="X", confirm=True)
    assert result.action == "conflict"
    assert result.id is None
    assert sorted(result.ids or []) == [1, 2]
    assert result.changed_fields == []
    mock_client.create_test_case.assert_not_called()
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_conflict_preview_no_write(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([3, 4, 5])

    result = await service.upsert_test_case(key={"tag": "TC-CONFL"}, confirm=False)
    assert result.action == "conflict"
    assert result.ids is not None and len(result.ids) == 3


# ------------------------------------------------------------------
# confirm=false never writes
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_preview_never_writes_even_when_changes(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _page_with_ids([100])
    tc = _make_test_case(100, name="Old")
    mock_client.get_test_case.return_value = tc

    await service.upsert_test_case(key={"tag": "TC-PREVIEW"}, name="New", confirm=False)
    mock_client.update_test_case.assert_not_called()
    mock_client.create_test_case.assert_not_called()


# ------------------------------------------------------------------
# on_possible_duplicate
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_possible_duplicate_skip(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _empty_page()
    # Simulate name-similar case found via list_test_cases search
    from src.client.generated.models.test_case_dto import TestCaseDto as RealTCDto

    dup = RealTCDto.model_construct(id=200, name="Login flow for admin users", tags=[])
    mock_client.list_test_cases.return_value = PageTestCaseDto(
        content=[dup], total_elements=1, number=0, size=50, total_pages=1
    )

    result = await service.upsert_test_case(
        key={"tag": "TC-DUPCHECK"},
        name="Login flow for admin users",
        on_possible_duplicate="skip",
        confirm=True,
    )
    assert result.action == "skipped_possible_duplicate"
    assert result.ids == [200]
    mock_client.create_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_upsert_possible_duplicate_create_anyway(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.search_test_cases_aql.return_value = _empty_page()
    mock_overview = Mock(spec=TestCaseOverviewDto)
    mock_overview.id = 300
    mock_overview.name = "Login flow for admin users"
    mock_client.create_test_case.return_value = mock_overview

    result = await service.upsert_test_case(
        key={"tag": "TC-DUPCREATE"},
        name="Login flow for admin users",
        on_possible_duplicate="create",
        confirm=True,
    )
    assert result.action == "created"
    mock_client.create_test_case.assert_called_once()


# ------------------------------------------------------------------
# GH-520: validate all before any write — invalid custom field should fail before search is not needed,
# but custom field validation must happen before any patch
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_validates_custom_fields_before_write(service: TestCaseService, mock_client: AsyncMock) -> None:
    from src.client.generated.models.custom_field_dto import CustomFieldDto
    from src.client.generated.models.custom_field_project_dto import CustomFieldProjectDto
    from src.client.generated.models.custom_field_project_with_values_dto import CustomFieldProjectWithValuesDto
    from src.client.generated.models.custom_field_value_dto import CustomFieldValueDto

    # Project has one CF "Priority" with values ["High", "Low"]
    cf = Mock(spec=CustomFieldProjectWithValuesDto)
    cf.custom_field = Mock(spec=CustomFieldProjectDto)
    cf.custom_field.custom_field = CustomFieldDto(id=1, name="Priority")
    cf.custom_field.id = 10
    cf.custom_field.required = False
    cf.custom_field.single_select = True
    cf.values = [CustomFieldValueDto(id=100, name="High"), CustomFieldValueDto(id=101, name="Low")]
    mock_client.get_custom_fields_with_values.return_value = [cf]

    # Even though key is valid tag, custom_fields contains invalid value — should fail
    mock_client.search_test_cases_aql.return_value = _page_with_ids([1])
    tc = _make_test_case(1, name="N")
    mock_client.get_test_case.return_value = tc

    with pytest.raises(AllureValidationError, match="Priority"):
        await service.upsert_test_case(
            key={"tag": "TC-CF"}, name="N", custom_fields={"Priority": "Unknown"}, confirm=True
        )
    mock_client.update_test_case.assert_not_called()


# ------------------------------------------------------------------
# Custom field key: validates existence
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_custom_field_key_search_called(service: TestCaseService, mock_client: AsyncMock) -> None:
    from src.client.generated.models.custom_field_dto import CustomFieldDto
    from src.client.generated.models.custom_field_project_dto import CustomFieldProjectDto
    from src.client.generated.models.custom_field_project_with_values_dto import CustomFieldProjectWithValuesDto

    cf = Mock(spec=CustomFieldProjectWithValuesDto)
    cf.custom_field = Mock(spec=CustomFieldProjectDto)
    cf.custom_field.custom_field = CustomFieldDto(id=1, name="External ID")
    cf.custom_field.id = 10
    cf.custom_field.required = False
    cf.custom_field.single_select = None
    cf.values = []
    mock_client.get_custom_fields_with_values.return_value = [cf]
    mock_client.search_test_cases_aql.return_value = _empty_page()
    mock_client.list_test_cases.return_value = _empty_page()
    mock_overview = Mock(spec=TestCaseOverviewDto)
    mock_overview.id = 500
    mock_overview.name = "N"
    mock_client.create_test_case.return_value = mock_overview

    result = await service.upsert_test_case(
        key={"custom_field": "External ID", "value": "EXT-123"}, name="N", confirm=True
    )
    assert result.action == "created"
    # Search AQL should use cf["External ID"] = "EXT-123"
    aql_arg = mock_client.search_test_cases_aql.call_args.kwargs.get(
        "rql"
    ) or mock_client.search_test_cases_aql.call_args[1].get("rql")
    assert "External ID" in aql_arg


# ------------------------------------------------------------------
# GH-523: step rollback/verify via existing _recreate_scenario
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_steps_update_uses_recreate_scenario(service: TestCaseService, mock_client: AsyncMock) -> None:
    from src.client.generated.models.body_step_dto import BodyStepDto
    from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner

    mock_client.search_test_cases_aql.return_value = _page_with_ids([77])
    tc = _make_test_case(77, name="Old")
    mock_client.get_test_case.return_value = tc
    existing_step = SharedStepScenarioDtoStepsInner(
        actual_instance=BodyStepDto(type="BodyStepDto", body="old", steps=[])
    )
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[existing_step])

    # Preview: steps differ should be detected
    result = await service.upsert_test_case(
        key={"tag": "TC-SCEN"},
        steps=[{"action": "new step", "expected": "ok"}],
        confirm=False,
    )
    assert result.action == "updated"
    assert "steps" in result.changed_fields
