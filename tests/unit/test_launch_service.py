"""Unit tests for LaunchService."""

from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from pydantic import ValidationError as PydanticValidationError

from src.client import (
    AllureClient,
    LaunchDetailResponse,
    LaunchResultTreeNode,
    LaunchResultTreePage,
    LaunchUploadResponseDto,
)
from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError, LaunchNotFoundError
from src.client.generated.models.aql_validate_response_dto import AqlValidateResponseDto
from src.client.generated.models.body_step_dto import BodyStepDto
from src.client.generated.models.find_all29200_response import FindAll29200Response
from src.client.generated.models.launch_dto import LaunchDto
from src.client.generated.models.launch_preview_dto import LaunchPreviewDto
from src.client.generated.models.page_launch_dto import PageLaunchDto
from src.client.generated.models.page_test_result_flat_dto import PageTestResultFlatDto
from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner
from src.client.generated.models.test_case_scenario_v2_dto import TestCaseScenarioV2Dto
from src.client.generated.models.test_fixture_result_v2_dto import TestFixtureResultV2Dto
from src.client.generated.models.test_result_attachment_row_dto import TestResultAttachmentRowDto
from src.client.generated.models.test_result_attachment_step_dto import TestResultAttachmentStepDto
from src.client.generated.models.test_result_attachment_step_dto_all_of_attachment import (
    TestResultAttachmentStepDtoAllOfAttachment,
)
from src.client.generated.models.test_result_body_step_dto import TestResultBodyStepDto
from src.client.generated.models.test_result_dto import TestResultDto
from src.client.generated.models.test_result_flat_dto import TestResultFlatDto
from src.client.generated.models.test_result_row_dto import TestResultRowDto
from src.client.generated.models.test_result_scenario_v2_dto import TestResultScenarioV2Dto
from src.client.generated.models.test_result_scenario_v2_dto_steps_inner import TestResultScenarioV2DtoStepsInner
from src.client.generated.models.test_session_response_dto import TestSessionResponseDto
from src.client.generated.models.test_status_count import TestStatusCount
from src.services.launch_service import LaunchDeleteResult, LaunchService


@pytest.fixture
def mock_client() -> MagicMock:
    client = MagicMock(spec=AllureClient)
    client.get_project.return_value = 1
    client.create_launch = AsyncMock()
    client.list_launches = AsyncMock()
    client.search_launches_aql = AsyncMock()
    client.validate_launch_query = AsyncMock(return_value=(True, 0))
    client.get_launch = AsyncMock()
    client.get_launch_core = AsyncMock()
    client.get_launch_execution_section = AsyncMock()
    client.get_launch_result_view = AsyncMock()
    client.get_launch_result_tree_page = AsyncMock()
    client.get_launch_base = AsyncMock()
    client.delete_launch = AsyncMock()
    client.close_launch = AsyncMock()
    client.reopen_launch = AsyncMock()
    client.list_launch_test_results = AsyncMock()
    client.rerun_test_results_bulk = AsyncMock()
    client.start_external_run = AsyncMock()
    client.start_manual_test_session = AsyncMock()
    client.submit_manual_test_results = AsyncMock()
    client.create_test_result = AsyncMock()
    client.resolve_test_result = AsyncMock()
    client.get_test_result = AsyncMock()
    client.get_test_result_execution = AsyncMock(return_value=TestResultScenarioV2Dto(steps=[]))
    client.get_test_result_execution_raw = AsyncMock(return_value={"steps": []})
    client.get_test_case_scenario = AsyncMock()
    client.add_test_result_attachment = AsyncMock()
    client.create_test_result_attachments = AsyncMock()
    client.add_test_fixture_attachment = AsyncMock()
    client.patch_test_result = AsyncMock()
    client.patch_test_result_attachment = AsyncMock()
    client.update_test_result_attachment_content = AsyncMock(return_value=200)
    client.get_test_result_fixtures = AsyncMock()
    client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[],
        total_elements=0,
        number=0,
        size=100,
        total_pages=1,
    )
    return client


@pytest.fixture
def service(mock_client: MagicMock) -> LaunchService:
    return LaunchService(client=mock_client)


def _manual_execution_with_steps(*steps: TestResultScenarioV2DtoStepsInner) -> TestResultScenarioV2Dto:
    return TestResultScenarioV2Dto.model_construct(steps=list(steps))


def _body_step(body: str) -> TestResultScenarioV2DtoStepsInner:
    return TestResultScenarioV2DtoStepsInner.model_construct(
        actual_instance=TestResultBodyStepDto.model_construct(type="TestResultBodyStepDto", body=body)
    )


def _attachment_step(attachment_id: int, name: str) -> TestResultScenarioV2DtoStepsInner:
    attachment_row = TestResultAttachmentRowDto.model_construct(
        entity="TestResultAttachmentRowDto",
        id=attachment_id,
        name=name,
    )
    return TestResultScenarioV2DtoStepsInner.model_construct(
        actual_instance=TestResultAttachmentStepDto.model_construct(
            type="TestResultAttachmentStepDto",
            attachment_id=attachment_id,
            attachment=TestResultAttachmentStepDtoAllOfAttachment.model_construct(actual_instance=attachment_row),
        )
    )


def _scenario_body_step(body: str) -> SharedStepScenarioDtoStepsInner:
    return SharedStepScenarioDtoStepsInner(actual_instance=BodyStepDto.model_construct(type="BodyStepDto", body=body))


@pytest.fixture
def upstream_schema_error() -> PydanticValidationError:
    with pytest.raises(PydanticValidationError) as error:
        TestStatusCount.from_dict({"count": 1, "status": "synthetic_future_status"})
    assert error.value.errors()[0]["loc"] == ("status",)
    assert error.value.errors()[0]["type"] == "enum"
    return error.value


@pytest.fixture
def execution_client(mock_client: MagicMock) -> MagicMock:
    page = SimpleNamespace(content=[], last=True, total_pages=1)
    mock_client.get_launch_core.return_value = LaunchDetailResponse(
        base=LaunchDto(id=12, name="Launch", project_id=1, closed=True),
        preview=LaunchPreviewDto(statistic=[TestStatusCount(count=1, status="passed")]),
    )
    mock_client.get_launch_execution_section.return_value = page
    mock_client.get_launch_result_view.return_value = {"groups": [], "leafs": []}
    mock_client.list_launch_test_results.return_value = page
    mock_client.list_trees.return_value = page
    return mock_client


def _assert_schema_diagnostic(issue: object, section: str, count: int | None = None) -> None:
    assert asdict(issue) == {
        "section": section,
        "reason": "upstream_schema_error",
        "status_code": None,
        "message": "Optional launch execution data is unavailable",
        "items_retrieved": count,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("section", ["duration", "result_timeline", "result_defect_tree", "statistic"])
async def test_launch_optional_simple_schema_error_preserves_core(
    service: LaunchService, execution_client: MagicMock, upstream_schema_error: PydanticValidationError, section: str
) -> None:
    async def read(read_section: str, *_args: object, **_kwargs: object) -> object:
        if read_section == section:
            raise upstream_schema_error
        return SimpleNamespace(content=[], last=True)

    execution_client.get_launch_execution_section.side_effect = read
    execution_client.get_launch_result_view.side_effect = read

    result = await service.get_launch(12, include_execution_results=True)

    assert result.id == 12
    assert result.partial is True
    assert len(result.unavailable_sections) == 1
    _assert_schema_diagnostic(result.unavailable_sections[0], section)
    execution_client.list_launch_test_results.assert_awaited_once()
    execution_client.list_trees.assert_awaited_once()
    if section == "statistic":
        assert result.statistic == execution_client.get_launch_core.return_value.preview.statistic


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "section",
    [
        "variables",
        "defects",
        "member_stats",
        "muted_results",
        "retries",
        "unresolved_results",
        "flat_test_results",
        "core_test_result_index",
    ],
)
@pytest.mark.parametrize("later_page", [False, True])
async def test_launch_optional_page_schema_error_preserves_previous_items(
    service: LaunchService,
    mock_client: MagicMock,
    upstream_schema_error: PydanticValidationError,
    section: str,
    later_page: bool,
) -> None:
    first = SimpleNamespace(content=[{"id": 99}], last=False, number=0, total_pages=2)
    reader = (
        mock_client.list_launch_test_results
        if section == "flat_test_results"
        else mock_client.get_launch_result_view
        if section == "core_test_result_index"
        else mock_client.get_launch_execution_section
    )
    reader.side_effect = [first, upstream_schema_error] if later_page else [upstream_schema_error]

    items, issue = await service._collect_launch_execution_pages(section, 12)

    assert items == (({"id": 99},) if later_page else ())
    _assert_schema_diagnostic(issue, section, len(items))
    assert reader.await_count == (2 if later_page else 1)


@pytest.mark.asyncio
async def test_launch_selected_tree_schema_error_returns_partial(
    service: LaunchService, execution_client: MagicMock, upstream_schema_error: PydanticValidationError
) -> None:
    execution_client.get_tree.side_effect = upstream_schema_error

    result = await service.get_launch(12, include_execution_results=True, tree_id=7)

    assert result.id == 12
    assert result.trees == ()
    assert result.partial is True
    _assert_schema_diagnostic(result.unavailable_sections[0], "trees", 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("later_page", [False, True])
async def test_launch_tree_catalog_schema_error_preserves_previous_trees(
    service: LaunchService, mock_client: MagicMock, upstream_schema_error: PydanticValidationError, later_page: bool
) -> None:
    first = SimpleNamespace(content=[SimpleNamespace(id=7, project_id=1)], last=False, number=0, total_pages=2)
    mock_client.list_trees.side_effect = [first, upstream_schema_error] if later_page else [upstream_schema_error]
    mock_client.get_launch_execution_section.return_value = SimpleNamespace(content=[], last=True)
    mock_client.get_launch_result_tree_page.return_value = SimpleNamespace(content=[], last=True)

    trees, issues = await service._collect_launch_trees(12, 1, None)

    assert len(trees) == int(later_page)
    _assert_schema_diagnostic(issues[0], "trees", len(trees))
    assert mock_client.get_launch_result_tree_page.await_count == int(later_page)


@pytest.mark.asyncio
@pytest.mark.parametrize("collector", ["widget", "hierarchy"])
@pytest.mark.parametrize("later_page", [False, True])
async def test_launch_tree_page_schema_error_preserves_previous_items(
    service: LaunchService,
    mock_client: MagicMock,
    upstream_schema_error: PydanticValidationError,
    collector: str,
    later_page: bool,
) -> None:
    first = SimpleNamespace(content=[{"id": 99}], last=False, number=0, total_pages=2)
    responses = [first, upstream_schema_error] if later_page else [upstream_schema_error]
    if collector == "widget":
        mock_client.get_launch_execution_section.side_effect = responses
        items, issue = await service._collect_launch_widget(12, 7)
        section = "trees.7.statistic_widget"
    else:
        mock_client.get_launch_result_tree_page.side_effect = responses
        items, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])
        issue = issues[0]
        section = "trees.7.hierarchy.root"

    assert items == (({"id": 99},) if later_page else ())
    _assert_schema_diagnostic(issue, section, len(items))


@pytest.mark.asyncio
async def test_launch_hierarchy_schema_error_keeps_siblings_and_prior_diagnostics(
    service: LaunchService, mock_client: MagicMock, upstream_schema_error: PydanticValidationError
) -> None:
    root = {
        "content": [{"id": 41, "type": "GROUP"}, {"id": 42, "type": "GROUP"}],
        "last": False,
        "number": 0,
        "total_pages": 2,
    }
    child = {"content": [{"id": 99, "type": "LEAF"}], "last": True}
    mock_client.get_launch_result_tree_page.side_effect = [root, upstream_schema_error, child, upstream_schema_error]

    nodes, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert nodes[0]["children"] == ()
    assert nodes[1]["children"] == ({"id": 99, "type": "LEAF"},)
    assert len(issues) == 2
    _assert_schema_diagnostic(issues[0], "trees.7.hierarchy.41", 1)
    _assert_schema_diagnostic(issues[1], "trees.7.hierarchy.root", 3)


@pytest.mark.asyncio
async def test_launch_core_schema_error_remains_fatal(
    service: LaunchService, execution_client: MagicMock, upstream_schema_error: PydanticValidationError
) -> None:
    execution_client.get_launch_core.side_effect = upstream_schema_error

    with pytest.raises(PydanticValidationError):
        await service.get_launch(12, include_execution_results=True)

    execution_client.get_launch_execution_section.assert_not_awaited()


@pytest.mark.asyncio
async def test_launch_selected_tree_project_mismatch_remains_fatal(
    service: LaunchService, execution_client: MagicMock
) -> None:
    execution_client.get_tree.return_value = SimpleNamespace(id=7, project_id=2)

    with pytest.raises(AllureValidationError, match="must belong to the launch project"):
        await service.get_launch(12, include_execution_results=True, tree_id=7)


@pytest.mark.asyncio
async def test_launch_optional_programming_error_remains_fatal(
    service: LaunchService, execution_client: MagicMock
) -> None:
    execution_client.get_launch_execution_section.side_effect = RuntimeError("unexpected implementation error")

    with pytest.raises(RuntimeError, match="unexpected implementation error"):
        await service.get_launch(12, include_execution_results=True)


@pytest.mark.asyncio
async def test_create_launch_minimal(service: LaunchService, mock_client: MagicMock) -> None:
    launch = LaunchDto(id=10, name="Launch 1", project_id=1)
    mock_client.create_launch.return_value = launch

    result = await service.create_launch(name="Launch 1")

    assert result.id == 10
    assert result.name == "Launch 1"
    mock_client.create_launch.assert_called_once()


@pytest.mark.asyncio
async def test_create_launch_invalid_name(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Launch name is required"):
        await service.create_launch(name="")


@pytest.mark.asyncio
async def test_create_launch_invalid_tag_type(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Tags must be a list"):
        await service.create_launch(name="Launch", tags="tag")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_list_launches_page_launch_dto(service: LaunchService, mock_client: MagicMock) -> None:
    page = PageLaunchDto(content=[LaunchDto(id=1, name="L1")], total_elements=1, number=0, size=20, total_pages=1)
    response = FindAll29200Response(page)
    mock_client.list_launches.return_value = response

    result = await service.list_launches(page=0, size=20)

    assert result.total == 1
    assert result.items[0].name == "L1"
    assert result.page == 0
    assert result.size == 20
    assert result.total_pages == 1


@pytest.mark.asyncio
async def test_list_launches_uses_compact_items_after_client_normalization(
    service: LaunchService, mock_client: MagicMock
) -> None:
    page = PageLaunchDto(content=[LaunchDto(id=2, name="Preview")], total_elements=1, number=0, size=20, total_pages=1)
    response = FindAll29200Response(page)
    mock_client.list_launches.return_value = response

    result = await service.list_launches(page=0, size=20)

    assert result.total == 1
    assert result.items[0].name == "Preview"
    assert result.page == 0
    assert result.size == 20
    assert result.total_pages == 1


@pytest.mark.asyncio
async def test_list_launches_falls_back_to_aql_when_search_is_rejected(
    service: LaunchService, mock_client: MagicMock
) -> None:
    page = PageLaunchDto(
        content=[LaunchDto(id=4, name="[Agent] Launch")],
        total_elements=1,
        number=0,
        size=20,
        total_pages=1,
    )
    mock_client.list_launches.side_effect = AllureValidationError("invalid search")
    mock_client.search_launches_aql.return_value = page

    result = await service.list_launches(search="[Agent]")

    assert result.total == 1
    mock_client.search_launches_aql.assert_awaited_once_with(
        project_id=1,
        rql='name ~= "[Agent]"',
        page=0,
        size=20,
        sort=None,
    )


@pytest.mark.asyncio
async def test_list_launches_does_not_fallback_when_filter_scope_is_present(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launches.side_effect = AllureValidationError("invalid search")

    with pytest.raises(AllureValidationError, match="invalid search"):
        await service.list_launches(search="[Agent]", filter_id=42)

    mock_client.search_launches_aql.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_launches_treats_blank_search_as_no_filter(service: LaunchService, mock_client: MagicMock) -> None:
    page = PageLaunchDto(
        content=[LaunchDto(id=5, name="No Filter")],
        total_elements=1,
        number=0,
        size=20,
        total_pages=1,
    )
    mock_client.list_launches.return_value = FindAll29200Response(page)

    result = await service.list_launches(search="   ")

    assert result.total == 1
    mock_client.list_launches.assert_awaited_once_with(
        project_id=1,
        page=0,
        size=20,
        search=None,
        filter_id=None,
        sort=None,
    )
    mock_client.search_launches_aql.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_launches_aql(service: LaunchService, mock_client: MagicMock) -> None:
    page = PageLaunchDto(content=[LaunchDto(id=3, name="AQL")], total_elements=1, number=0, size=20, total_pages=1)
    mock_client.search_launches_aql.return_value = page

    result = await service.search_launches_aql(rql='name="AQL"')

    assert result.total == 1
    assert result.items[0].name == "AQL"
    assert result.page == 0
    assert result.size == 20
    assert result.total_pages == 1
    mock_client.search_launches_aql.assert_called_once()


@pytest.mark.asyncio
async def test_list_launches_invalid_project_id(service: LaunchService) -> None:
    service._project_id = 0
    with pytest.raises(AllureValidationError, match="Project ID is required"):
        await service.list_launches()


@pytest.mark.asyncio
async def test_get_launch_valid(service: LaunchService, mock_client: MagicMock) -> None:
    launch = LaunchDto(id=12, name="Launch")
    mock_client.get_launch.return_value = launch

    result = await service.get_launch(12)

    assert result.id == 12
    mock_client.get_launch.assert_called_once_with(12)


@pytest.mark.asyncio
async def test_get_launch_merges_base_metadata_and_preserves_zero_counts(
    service: LaunchService, mock_client: MagicMock
) -> None:
    base = LaunchDto(id=12, name="Launch", autoclose=True, tags=[])
    preview = LaunchPreviewDto(id=12, known_defects_count=0, new_defects_count=0, statistic=[])
    mock_client.get_launch.return_value = LaunchDetailResponse(base=base, preview=preview)

    result = await service.get_launch(12)

    assert result.autoclose is True
    assert result.known_defects_count == 0
    assert result.new_defects_count == 0
    assert result.statistic == []


@pytest.mark.asyncio
async def test_get_launch_invalid_id(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Launch ID must be a positive integer"):
        await service.get_launch(0)


@pytest.mark.asyncio
async def test_get_launch_not_found_maps_error(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.get_launch.side_effect = AllureNotFoundError("Not found", status_code=404, response_body="{}")

    with pytest.raises(LaunchNotFoundError, match="Launch ID 99 not found"):
        await service.get_launch(99)


@pytest.mark.asyncio
async def test_get_launch_execution_snapshot_is_opt_in_and_does_not_fetch_result_details(
    service: LaunchService, mock_client: MagicMock
) -> None:
    page = SimpleNamespace(content=[], last=True, total_pages=1)
    mock_client.get_launch_core.return_value = LaunchDetailResponse(
        base=LaunchDto(id=12, name="Launch", project_id=1, closed=False), preview=LaunchPreviewDto()
    )
    mock_client.get_launch_execution_section.return_value = page
    mock_client.get_launch_result_view.return_value = {"groups": [], "leafs": []}
    mock_client.list_launch_test_results.return_value = page
    mock_client.list_trees.return_value = page

    result = await service.get_launch(12, include_execution_results=True)

    assert result.execution_snapshot is not None
    assert result.partial is False
    assert result.flat_test_results == ()
    assert result.trees == ()
    mock_client.get_launch.assert_not_awaited()
    mock_client.get_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_launch_execution_keeps_base_when_optional_section_fails(
    service: LaunchService, mock_client: MagicMock
) -> None:
    page = SimpleNamespace(content=[], last=True, total_pages=1)
    mock_client.get_launch_core.return_value = LaunchDetailResponse(
        base=LaunchDto(id=12, name="Launch", project_id=1, closed=True), preview=LaunchPreviewDto()
    )

    async def execution_section(section: str, *_args: object, **_kwargs: object) -> object:
        if section == "duration":
            raise AllureAPIError("duration unavailable", status_code=503)
        return page

    mock_client.get_launch_execution_section.side_effect = execution_section
    mock_client.get_launch_result_view.return_value = {"groups": [], "leafs": []}
    mock_client.list_launch_test_results.return_value = page
    mock_client.list_trees.return_value = page

    result = await service.get_launch(12, include_execution_results=True)

    assert result.id == 12
    assert result.partial is True
    assert result.unavailable_sections is not None
    assert result.unavailable_sections[0].section == "duration"


@pytest.mark.asyncio
async def test_get_launch_execution_keeps_base_when_selected_tree_read_fails(
    service: LaunchService, mock_client: MagicMock
) -> None:
    page = SimpleNamespace(content=[], last=True, total_pages=1)
    mock_client.get_launch_core.return_value = LaunchDetailResponse(
        base=LaunchDto(id=12, name="Launch", project_id=1, closed=True), preview=LaunchPreviewDto()
    )
    mock_client.get_launch_execution_section.return_value = page
    mock_client.get_launch_result_view.return_value = {"groups": [], "leafs": []}
    mock_client.list_launch_test_results.return_value = page
    mock_client.get_tree = AsyncMock(side_effect=AllureAPIError("tree unavailable", status_code=503))

    result = await service.get_launch(12, include_execution_results=True, tree_id=7)

    assert result.id == 12
    assert result.trees == ()
    assert result.partial is True
    assert result.unavailable_sections is not None
    assert result.unavailable_sections[-1].section == "trees"


@pytest.mark.asyncio
async def test_launch_execution_reports_malformed_page_metadata(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.list_launch_test_results.return_value = SimpleNamespace(content=[{"id": 1}], last=False, total_pages=0)

    items, issue = await service._collect_launch_execution_pages("flat_test_results", 12)

    assert items == ({"id": 1},)
    assert issue is not None
    assert issue.reason == "malformed_pagination"
    assert issue.items_retrieved == 1


@pytest.mark.asyncio
async def test_launch_execution_does_not_publish_a_repeated_page(
    service: LaunchService, mock_client: MagicMock
) -> None:
    first = SimpleNamespace(content=[{"id": 1, "status": "passed"}], last=False, number=0, total_pages=2)
    repeated = SimpleNamespace(content=[{"id": 1, "status": "passed"}], last=True, number=1, total_pages=2)
    mock_client.list_launch_test_results.side_effect = [first, repeated]

    items, issue = await service._collect_launch_execution_pages("flat_test_results", 12)

    assert items == ({"id": 1, "status": "passed"},)
    assert issue is not None
    assert issue.reason == "pagination_non_progress"
    assert issue.items_retrieved == 1


@pytest.mark.asyncio
async def test_launch_execution_reports_nonterminal_empty_page_without_totals(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = SimpleNamespace(content=[], last=False)

    items, issue = await service._collect_launch_execution_pages("flat_test_results", 12)

    assert items == ()
    assert issue is not None
    assert issue.reason == "pagination_non_progress"
    assert issue.items_retrieved == 0


@pytest.mark.asyncio
async def test_get_launch_rejects_tree_selection_without_execution_results(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="tree_id requires include_execution_results=true"):
        await service.get_launch(12, tree_id=5)


@pytest.mark.asyncio
async def test_launch_hierarchy_recurses_through_group_paths(service: LaunchService, mock_client: MagicMock) -> None:
    root = {"content": [{"id": 41, "name": "Suite", "type": "GROUP"}], "last": True}
    child = {"content": [{"id": 99, "name": "Result", "status": "broken", "type": "LEAF"}], "last": True}
    mock_client.get_launch_result_tree_page.side_effect = [root, child]

    nodes, issue = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert issue == []
    assert nodes == (
        {
            "id": 41,
            "name": "Suite",
            "type": "GROUP",
            "children": ({"id": 99, "name": "Result", "status": "broken", "type": "LEAF"},),
        },
    )
    assert mock_client.get_launch_result_tree_page.await_args_list[1].kwargs["path"] == [41]


@pytest.mark.asyncio
async def test_launch_hierarchy_accepts_client_owned_tree_nodes(service: LaunchService, mock_client: MagicMock) -> None:
    root = LaunchResultTreePage(content=(LaunchResultTreeNode(id=41, name="Suite", type="GROUP"),), last=True)
    child = LaunchResultTreePage(
        content=(LaunchResultTreeNode(id=99, name="Result", status="broken", type="LEAF"),), last=True
    )
    mock_client.get_launch_result_tree_page.side_effect = [root, child]

    nodes, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert issues == []
    assert nodes[0]["children"][0]["id"] == 99


@pytest.mark.asyncio
async def test_launch_hierarchy_continues_after_a_failed_sibling_branch(
    service: LaunchService, mock_client: MagicMock
) -> None:
    root = {
        "content": [
            {"id": 41, "name": "Unavailable suite", "type": "GROUP"},
            {"id": 42, "name": "Available suite", "type": "GROUP"},
        ],
        "last": True,
    }
    second_child = {"content": [{"id": 99, "status": "broken", "type": "LEAF"}], "last": True}

    async def hierarchy_page(*_args: object, **kwargs: object) -> object:
        path = kwargs["path"]
        if path is None:
            return root
        if path == [41]:
            raise AllureAPIError("branch unavailable", status_code=503)
        assert path == [42]
        return second_child

    mock_client.get_launch_result_tree_page.side_effect = hierarchy_page

    nodes, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert nodes[1]["children"] == ({"id": 99, "status": "broken", "type": "LEAF"},)
    assert issues[0].section == "trees.7.hierarchy.41"
    assert issues[0].items_retrieved == 1


@pytest.mark.asyncio
async def test_launch_hierarchy_continues_after_a_malformed_group_node(
    service: LaunchService, mock_client: MagicMock
) -> None:
    root = {
        "content": [
            {"id": "not-an-id", "name": "Malformed suite", "type": "GROUP"},
            {"id": 99, "name": "Result", "status": "broken", "type": "LEAF"},
        ],
        "last": True,
    }
    mock_client.get_launch_result_tree_page.return_value = root

    nodes, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert nodes[0]["id"] == 99
    assert issues[0].reason == "malformed_group_node"


@pytest.mark.asyncio
async def test_launch_widget_stops_before_publishing_a_repeated_page(
    service: LaunchService, mock_client: MagicMock
) -> None:
    first = SimpleNamespace(content=[{"uid": "status", "statistic": []}], last=False, number=0, total_pages=2)
    repeated = SimpleNamespace(content=[{"uid": "status", "statistic": []}], last=True, number=1, total_pages=2)
    mock_client.get_launch_execution_section.side_effect = [first, repeated]

    items, issue = await service._collect_launch_widget(12, 7)

    assert items == ({"uid": "status", "statistic": []},)
    assert issue is not None
    assert issue.reason == "pagination_non_progress"


@pytest.mark.asyncio
async def test_launch_hierarchy_stops_before_publishing_a_repeated_page(
    service: LaunchService, mock_client: MagicMock
) -> None:
    first = {"content": [{"id": 99, "type": "LEAF"}], "last": False, "number": 0, "total_pages": 2}
    repeated = {"content": [{"id": 99, "type": "LEAF"}], "last": True, "number": 1, "total_pages": 2}
    mock_client.get_launch_result_tree_page.side_effect = [first, repeated]

    nodes, issues = await service._collect_launch_hierarchy(12, 7, (), set(), 0, [0])

    assert nodes == ({"id": 99, "type": "LEAF"},)
    assert issues[0].reason == "pagination_non_progress"


@pytest.mark.asyncio
async def test_launch_tree_catalog_stops_before_expanding_a_repeated_page(
    service: LaunchService, mock_client: MagicMock
) -> None:
    tree = SimpleNamespace(id=5, name="Suite", project_id=1)
    first = SimpleNamespace(content=[tree], last=False, number=0, total_pages=2)
    repeated = SimpleNamespace(content=[tree], last=True, number=1, total_pages=2)
    empty_page = SimpleNamespace(content=[], last=True, total_pages=1)
    mock_client.list_trees.side_effect = [first, repeated]
    mock_client.get_launch_execution_section.return_value = empty_page
    mock_client.get_launch_result_tree_page.return_value = empty_page

    trees, issues = await service._collect_launch_trees(12, 1, None)

    assert len(trees) == 1
    assert any(issue.section == "trees" and issue.reason == "pagination_non_progress" for issue in issues)


@pytest.mark.asyncio
async def test_launch_tree_collection_reports_malformed_catalog_metadata(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_trees = AsyncMock(
        return_value=SimpleNamespace(content=[SimpleNamespace(id="not-an-id")], last=True, total_pages=1)
    )

    trees, issues = await service._collect_launch_trees(12, 1, None)

    assert trees == ()
    assert issues[0].section == "trees.metadata"
    assert issues[0].reason == "malformed_tree_metadata"


@pytest.mark.asyncio
async def test_delete_launch_success(service: LaunchService, mock_client: MagicMock) -> None:
    result = await service.delete_launch(88)

    assert isinstance(result, LaunchDeleteResult)
    assert result.launch_id == 88
    assert result.status == "deleted"
    assert result.message == "Launch 88 was deleted."
    mock_client.get_launch.assert_not_called()
    mock_client.delete_launch.assert_called_once_with(88)


@pytest.mark.asyncio
async def test_delete_launch_invalid_id(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Launch ID must be a positive integer"):
        await service.delete_launch(0)


@pytest.mark.asyncio
async def test_delete_launch_already_deleted(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.delete_launch.side_effect = AllureNotFoundError("Not found", status_code=404, response_body="{}")

    result = await service.delete_launch(99)

    assert result.launch_id == 99
    assert result.status == "already_deleted"
    assert "already deleted" in result.message
    mock_client.get_launch.assert_not_called()
    mock_client.delete_launch.assert_called_once_with(99)


@pytest.mark.asyncio
async def test_delete_launch_repeated_success_does_not_fetch_deleted_launch(
    service: LaunchService, mock_client: MagicMock
) -> None:
    first_result = await service.delete_launch(99)
    second_result = await service.delete_launch(99)

    assert first_result.status == "deleted"
    assert second_result.status == "deleted"
    mock_client.get_launch.assert_not_called()
    assert mock_client.delete_launch.await_count == 2


@pytest.mark.asyncio
async def test_delete_launch_propagates_non_not_found_api_error(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.delete_launch.side_effect = AllureAPIError("Server error", status_code=500, response_body="{}")

    with pytest.raises(AllureAPIError, match="Server error"):
        await service.delete_launch(99)

    mock_client.get_launch.assert_not_called()
    mock_client.delete_launch.assert_called_once_with(99)


@pytest.mark.asyncio
async def test_validate_launch_query_returns_validation_tuple(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.validate_launch_query.return_value = AqlValidateResponseDto(valid=True, count=3)

    result = await service.validate_launch_query('name = "Run"')

    assert result == (True, 3)
    mock_client.validate_launch_query.assert_awaited_once_with(project_id=1, rql='name = "Run"')


@pytest.mark.asyncio
async def test_validate_launch_query_rejects_unexpected_api_payload(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.validate_launch_query.return_value = object()

    with pytest.raises(AllureValidationError, match="Unexpected validation response from API"):
        await service.validate_launch_query('name = "Run"')


@pytest.mark.asyncio
async def test_close_launch_valid(service: LaunchService, mock_client: MagicMock) -> None:
    open_launch = LaunchDto(id=15, name="Launch 15", closed=False)
    closed_launch = LaunchDto(id=15, name="Launch 15", closed=True)
    mock_client.get_launch_base.side_effect = [open_launch, closed_launch]

    result = await service.close_launch(15)

    assert result.id == 15
    assert result.closed is True
    assert getattr(result, "close_report_generation", None) == "scheduled"
    mock_client.close_launch.assert_called_once_with(15)
    assert mock_client.get_launch_base.call_count == 2


@pytest.mark.asyncio
async def test_close_launch_when_already_closed_marks_report_state(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    already_closed = LaunchDto(id=18, name="Launch 18", closed=True)
    mock_client.get_launch_base.side_effect = [already_closed, already_closed]

    result = await service.close_launch(18)

    assert result.closed is True
    assert getattr(result, "close_report_generation", None) == "already-closed"


@pytest.mark.asyncio
async def test_close_launch_invalid_id(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Launch ID must be a positive integer"):
        await service.close_launch(0)


@pytest.mark.asyncio
async def test_close_launch_not_found_maps_error(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.close_launch.side_effect = AllureNotFoundError("Not found", status_code=404, response_body="{}")

    with pytest.raises(LaunchNotFoundError, match="Launch ID 41 not found"):
        await service.close_launch(41)


@pytest.mark.asyncio
async def test_close_launch_invalid_transition_bubbles_api_error(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.close_launch.side_effect = AllureAPIError(
        "API request failed: Launch is already closed",
        status_code=409,
        response_body='{"message":"already closed"}',
    )

    with pytest.raises(AllureAPIError, match="already closed"):
        await service.close_launch(20)


@pytest.mark.asyncio
async def test_reopen_launch_valid(service: LaunchService, mock_client: MagicMock) -> None:
    reopened_launch = LaunchDto(id=16, name="Launch 16", closed=False)
    mock_client.get_launch_base.return_value = reopened_launch

    result = await service.reopen_launch(16)

    assert result.id == 16
    assert result.closed is False
    mock_client.reopen_launch.assert_called_once_with(16)
    mock_client.get_launch_base.assert_called_once_with(16)


@pytest.mark.asyncio
async def test_reopen_launch_unexpectedly_closed_raises(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.get_launch_base.return_value = LaunchDto(id=17, name="Launch 17", closed=True)

    with pytest.raises(AllureAPIError, match="was not reopened by API"):
        await service.reopen_launch(17)


@pytest.mark.asyncio
async def test_reopen_launch_invalid_id(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Launch ID must be a positive integer"):
        await service.reopen_launch(0)


@pytest.mark.asyncio
async def test_reopen_launch_not_found_maps_error(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.reopen_launch.side_effect = AllureNotFoundError("Not found", status_code=404, response_body="{}")

    with pytest.raises(LaunchNotFoundError, match="Launch ID 42 not found"):
        await service.reopen_launch(42)


@pytest.mark.asyncio
async def test_reopen_launch_invalid_transition_bubbles_api_error(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.reopen_launch.side_effect = AllureAPIError(
        "API request failed: Launch is already open",
        status_code=409,
        response_body='{"message":"already open"}',
    )

    with pytest.raises(AllureAPIError, match="already open"):
        await service.reopen_launch(21)


@pytest.mark.asyncio
async def test_upload_results_to_launch_calls_client(service: LaunchService, mock_client: MagicMock) -> None:
    upload_response = LaunchUploadResponseDto(launch_id=22, files_count=2)
    mock_client.upload_results_to_launch = AsyncMock(return_value=upload_response)

    result = await service.upload_results_to_launch(launch_id=22, files=[("a.json", b"{}")])

    assert result.launch_id == 22
    assert result.files_count == 2
    mock_client.upload_results_to_launch.assert_called_once()


@pytest.mark.asyncio
async def test_upload_results_to_launch_requires_files(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="files must be a non-empty list"):
        await service.upload_results_to_launch(launch_id=22, files=[])


@pytest.mark.asyncio
async def test_add_results_batches_normalized_results_for_a_launch(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.create_test_result.side_effect = [TestResultDto(id=501), TestResultDto(id=502)]

    result = await service.add_results(
        launch_id=22,
        results=[
            {
                "test_case_id": 91,
                "status": "passed",
                "start": 1000,
                "stop": 1250,
                "message": "Completed",
            },
            {
                "test_case_id": 92,
                "status": "failed",
                "duration": 300,
            },
        ],
    )

    assert result.launch_id == 22
    assert result.requested_count == 2
    assert result.uploaded_count == 2
    assert result.result_ids == [501, 502]
    assert result.failures == []
    first_payload = mock_client.create_test_result.await_args_list[0].args[0]
    second_payload = mock_client.create_test_result.await_args_list[1].args[0]
    assert first_payload.launch_id == 22
    assert first_payload.test_case_id == 91
    assert first_payload.name == "Test case 91"
    assert first_payload.status.value == "passed"
    assert first_payload.duration == 250
    assert first_payload.message == "Completed"
    assert second_payload.duration == 300
    assert first_payload.manual is True


@pytest.mark.asyncio
async def test_add_results_maps_tags_links_and_manual_mode(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.create_test_result.return_value = TestResultDto(id=501)

    await service.add_results(
        launch_id=22,
        results=[
            {
                "test_case_id": 91,
                "status": "failed",
                "tags": ["REQ-1"],
                "links": [{"name": "BUG-1", "url": "https://example.test/BUG-1", "type": "issue"}],
                "manual": False,
            }
        ],
    )

    payload = mock_client.create_test_result.await_args.args[0]
    assert payload.manual is False
    assert [tag.name for tag in payload.tags] == ["REQ-1"]
    assert [(link.name, link.url, link.type) for link in payload.links] == [
        ("BUG-1", "https://example.test/BUG-1", "issue")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("invalid_result", "message"),
    [
        ({"unexpected": True}, r"results\[1\]\.unexpected is not supported"),
        ({"manual": "false"}, r"results\[1\]\.manual must be a boolean"),
    ],
)
async def test_add_results_validates_entire_batch_before_remote_calls(
    service: LaunchService, mock_client: MagicMock, invalid_result: dict[str, object], message: str
) -> None:
    with pytest.raises(AllureValidationError, match=message):
        await service.add_results(
            launch_id=22,
            results=[
                {"test_case_id": 91, "status": "passed"},
                {"test_case_id": 92, "status": "failed", **invalid_result},
            ],
        )

    mock_client.get_launch.assert_not_awaited()
    mock_client.create_test_result.assert_not_awaited()


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ({"test_case_id": 91, "status": "passed", "surprise": True}, r"results\[0\]\.surprise is not supported"),
        ({"test_case_id": 91, "status": "passed", "manual": "false"}, r"results\[0\]\.manual must be a boolean"),
        ({"test_case_id": 91, "status": "passed", "tags": [1]}, r"results\[0\]\.tags: Tag at index 0 must be a string"),
        (
            {"test_case_id": 91, "status": "passed", "links": [{"name": "BUG"}]},
            r"links\[0\] requires non-empty name and url",
        ),
        (
            {"test_case_id": 91, "status": "passed", "links": [{"name": " ", "url": "https://example.test"}]},
            r"links\[0\] requires non-empty name and url",
        ),
        (
            {"test_case_id": 91, "status": "passed", "links": [{"name": "BUG", "url": "url", "type": 2}]},
            r"results\[0\]\.links: Link at index 0 'type' must be a string",
        ),
        (
            {
                "test_case_id": 91,
                "status": "passed",
                "links": [{"name": "BUG", "url": "https://example.test/BUG", "href": "ignored"}],
            },
            r"links\[0\]\.href is not supported",
        ),
    ],
)
def test_build_upload_test_result_rejects_unknown_or_malformed_fields(
    service: LaunchService, result: dict[str, object], message: str
) -> None:
    with pytest.raises(AllureValidationError, match=message):
        service._build_upload_test_result(result, index=0)


@pytest.mark.asyncio
async def test_add_results_reports_partial_failures(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.create_test_result.side_effect = [
        TestResultDto(id=501),
        AllureAPIError("TestOps rejected the result"),
    ]

    result = await service.add_results(
        launch_id=22,
        results=[
            {"test_case_id": 91, "status": "passed"},
            {"test_case_id": 92, "status": "failed"},
        ],
    )

    assert result.requested_count == 2
    assert result.uploaded_count == 1
    assert result.result_ids == [501]
    assert [(failure.index, failure.message) for failure in result.failures] == [(1, "TestOps rejected the result")]


@pytest.mark.asyncio
async def test_add_results_rejects_batches_larger_than_limit(service: LaunchService, mock_client: MagicMock) -> None:
    with pytest.raises(AllureValidationError, match="at most 1000 items"):
        await service.add_results(
            launch_id=22,
            results=[{"test_case_id": 91, "status": "passed"}] * 1001,
        )

    mock_client.get_launch.assert_not_awaited()
    mock_client.create_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_results_rejects_invalid_status_before_creating_a_session(
    service: LaunchService, mock_client: MagicMock
) -> None:
    with pytest.raises(AllureValidationError, match="Allowed values: failed, broken, passed, skipped, unknown"):
        await service.add_results(
            launch_id=22,
            results=[{"test_case_id": 91, "status": "Kinda Passed"}],
        )

    mock_client.get_launch.assert_not_awaited()
    mock_client.create_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_results_maps_missing_launch_to_launch_not_found(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_launch_base.side_effect = AllureNotFoundError("missing", status_code=404, response_body="{}")

    with pytest.raises(LaunchNotFoundError, match="Launch ID 22 not found"):
        await service.add_results(
            launch_id=22,
            results=[{"test_case_id": 91, "status": "passed"}],
        )

    mock_client.create_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_launch_test_results_applies_manual_and_failed_filters(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[
            TestResultFlatDto(id=101, test_case_id=11, name="Manual Failed", manual=True, status="failed"),
            TestResultFlatDto(id=102, test_case_id=12, name="Automated Passed", manual=False, status="passed"),
        ],
        total_elements=2,
        number=0,
        size=100,
        total_pages=1,
    )

    result = await service.list_launch_test_results(launch_id=9, manual_only=True, failed_only=True, size=20)

    assert result.total == 1
    assert len(result.items) == 1
    assert result.items[0].result_id == 101
    mock_client.list_launch_test_results.assert_awaited_once_with(
        9,
        page=0,
        size=100,
        search=None,
        filter_id=None,
        sort=None,
    )


@pytest.mark.asyncio
async def test_resolve_launch_test_result_for_test_case_returns_unique_active_match(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[
            TestResultFlatDto(id=101, test_case_id=11, name="Manual Failed", manual=True, status="failed"),
            TestResultFlatDto(id=102, test_case_id=11, name="Manual Active", manual=True, status=None),
            TestResultFlatDto(id=103, test_case_id=12, name="Other", manual=True, status=None),
        ],
        total_elements=3,
        number=0,
        size=100,
        total_pages=1,
    )

    result = await service.resolve_launch_test_result_for_test_case(launch_id=9, test_case_id=11, status=None)

    assert result.result_id == 102
    assert result.status is None


@pytest.mark.asyncio
async def test_resolve_launch_test_result_for_test_case_rejects_ambiguous_matches(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[
            TestResultFlatDto(id=101, test_case_id=11, name="Manual Active 1", manual=True, status=None),
            TestResultFlatDto(id=102, test_case_id=11, name="Manual Active 2", manual=True, status=None),
        ],
        total_elements=2,
        number=0,
        size=100,
        total_pages=1,
    )

    with pytest.raises(AllureValidationError, match="Expected exactly one visible manual launch result"):
        await service.resolve_launch_test_result_for_test_case(launch_id=9, test_case_id=11, status=None)


@pytest.mark.asyncio
async def test_resolve_launch_test_result_for_test_case_reports_missing_match(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[TestResultFlatDto(id=101, test_case_id=11, name="Manual Failed", manual=True, status="failed")],
        total_elements=1,
        number=0,
        size=100,
        total_pages=1,
    )

    with pytest.raises(AllureNotFoundError, match="No visible manual launch result found"):
        await service.resolve_launch_test_result_for_test_case(launch_id=9, test_case_id=11, status=None)


@pytest.mark.asyncio
async def test_rerun_test_results_manually_builds_bulk_payload(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[
            TestResultFlatDto(id=201, test_case_id=11, name="Manual Failed 1", manual=True, status="failed"),
            TestResultFlatDto(id=202, test_case_id=12, name="Manual Failed 2", manual=True, status="failed"),
        ],
        total_elements=2,
        number=0,
        size=100,
        total_pages=1,
    )

    result = await service.rerun_test_results_manually(
        launch_id=15,
        result_ids=[201, 202],
        assignees=["alice"],
        force_manual=True,
    )

    assert result.scheduled_count == 2
    payload = mock_client.rerun_test_results_bulk.await_args.args[0]
    assert payload.force_manual is True
    assert payload.assignees == ["alice"]
    assert payload.selection.launch_id == 15
    assert payload.selection.leafs_include == [201, 202]


@pytest.mark.asyncio
async def test_rerun_test_results_manually_identifies_missing_result_ids(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[TestResultFlatDto(id=201, test_case_id=11, name="Manual Failed 1", manual=True, status="failed")],
        total_elements=1,
        number=0,
        size=100,
        total_pages=1,
    )

    with pytest.raises(AllureNotFoundError, match="Result ID 202 not found in launch ID 15"):
        await service.rerun_test_results_manually(launch_id=15, result_ids=[201, 202])

    mock_client.rerun_test_results_bulk.assert_not_awaited()


@pytest.mark.asyncio
async def test_rerun_test_results_manually_falls_back_to_direct_lookup_for_new_results(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[],
        total_elements=0,
        number=0,
        size=100,
        total_pages=1,
    )
    mock_client.get_test_result.return_value = TestResultDto(id=201, launch_id=15, name="Manual Failed 1")

    result = await service.rerun_test_results_manually(
        launch_id=15,
        result_ids=[201],
        assignees=["alice"],
        force_manual=True,
    )

    assert result.scheduled_count == 1
    mock_client.get_test_result.assert_awaited_once_with(201)
    mock_client.rerun_test_results_bulk.assert_awaited_once()


@pytest.mark.asyncio
async def test_rerun_test_results_manually_rejects_results_from_other_launches(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[],
        total_elements=0,
        number=0,
        size=100,
        total_pages=1,
    )
    mock_client.get_test_result.return_value = TestResultDto(id=202, launch_id=99, name="Manual Failed 2")

    with pytest.raises(AllureNotFoundError, match="Result ID 202 not found in launch ID 15"):
        await service.rerun_test_results_manually(launch_id=15, result_ids=[202])

    mock_client.rerun_test_results_bulk.assert_not_awaited()


@pytest.mark.asyncio
async def test_rerun_test_results_manually_reports_multiple_missing_ids_after_direct_lookup(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.list_launch_test_results.return_value = PageTestResultFlatDto(
        content=[],
        total_elements=0,
        number=0,
        size=100,
        total_pages=1,
    )
    mock_client.get_test_result.side_effect = [
        AllureNotFoundError("Not found", status_code=404, response_body="{}"),
        AllureNotFoundError("Not found", status_code=404, response_body="{}"),
    ]

    with pytest.raises(AllureNotFoundError, match=r"Result IDs 203, 204 not found in launch ID 15"):
        await service.rerun_test_results_manually(launch_id=15, result_ids=[203, 204])

    assert mock_client.get_test_result.await_count == 2
    mock_client.rerun_test_results_bulk.assert_not_awaited()


@pytest.mark.asyncio
async def test_start_manual_test_session_maps_environment(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.start_manual_test_session.return_value = TestSessionResponseDto(
        id=44,
        launch_id=22,
        job_id=7,
        job_run_id=8,
        project_id=1,
    )

    result = await service.start_manual_test_session(
        22,
        environment=[{"key": "browser", "value": "chrome"}],
    )

    assert result.test_session_id == 44
    mock_client.start_external_run.assert_awaited_once()
    external_payload = mock_client.start_external_run.await_args.args[0]
    assert external_payload.project_id == 1
    assert external_payload.launch.id == 22
    assert isinstance(external_payload.job.uid, str)
    assert isinstance(external_payload.job_run.uid, str)
    payload = mock_client.start_manual_test_session.await_args.args[0]
    assert payload.launch_id == 22
    assert payload.project_id == 1
    assert payload.job_uid == external_payload.job.uid
    assert payload.job_run_uid == external_payload.job_run.uid
    assert payload.environment[0].key == "browser"
    assert payload.environment[0].value == "chrome"


@pytest.mark.asyncio
async def test_submit_manual_test_results_maps_nested_steps(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.get_test_result.return_value = TestResultDto(
        id=91,
        launch_id=12,
        test_case_id=91,
        name="Manual login test",
        full_name="Manual login test",
        manual=True,
    )
    mock_client.resolve_test_result.return_value = TestResultRowDto(
        id=91,
        name="Manual login test",
        test_case_id=91,
    )
    mock_client.list_test_result_attachments.return_value = SimpleNamespace(
        content=[TestResultAttachmentRowDto.model_construct(entity="test_result", id=701, name="evidence.txt")],
        total_pages=1,
    )

    result = await service.submit_manual_test_results(
        44,
        results=[
            {
                "result_id": 91,
                "status": "passed",
                "start": 1000,
                "stop": 2000,
                "message": "Completed",
                "steps": [
                    {
                        "type": "body",
                        "body": "Open the launch",
                        "status": "passed",
                    }
                ],
            }
        ],
    )

    assert result.result_ids == [91]
    resolve_payload = mock_client.resolve_test_result.await_args.args[1]
    assert resolve_payload["status"] == "passed"
    assert resolve_payload["start"] == 1000
    assert resolve_payload["stop"] == 2000
    assert resolve_payload["duration"] == 1000
    assert resolve_payload["message"] == "Completed"
    execution = resolve_payload["execution"]
    assert isinstance(execution, dict)
    steps = execution["steps"]
    assert isinstance(steps, list)
    assert steps[0]["type"] == "body"
    assert steps[0]["body"] == "Open the launch"
    mock_client.create_test_result.assert_not_awaited()
    mock_client.patch_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_submit_manual_test_results_rejects_payload_without_result_or_launch_context(
    service: LaunchService,
) -> None:
    with pytest.raises(AllureValidationError, match=r"results\[0\]\.result_id is required"):
        await service.submit_manual_test_results(
            44,
            results=[
                {
                    "status": "passed",
                }
            ],
        )


@pytest.mark.asyncio
async def test_submit_manual_test_results_uses_create_fallback_without_result_id(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.create_test_result.return_value = TestResultDto(
        id=401,
        name="Fallback manual result",
        full_name="Fallback manual result",
    )

    result = await service.submit_manual_test_results(
        45,
        results=[
            {
                "launch_id": 13,
                "test_case_id": 92,
                "name": "Fallback manual result",
                "status": "passed",
            }
        ],
    )

    assert result.result_ids == [401]
    create_payload = mock_client.create_test_result.await_args.args[0]
    assert create_payload.launch_id == 13
    assert create_payload.test_case_id == 92
    assert create_payload.status == "passed"
    assert create_payload.manual is True
    mock_client.resolve_test_result.assert_not_awaited()


def test_build_upload_test_result_maps_full_payload(service: LaunchService) -> None:
    upload_payload = service._build_upload_test_result(
        {
            "test_case_id": 92,
            "name": "Fallback manual result",
            "status": "failed",
            "start": 1000,
            "stop": 2300,
            "message": "Observed a failure",
            "trace": "stacktrace",
            "description": "Longer operator notes",
            "precondition": "Session started",
            "expected_result": "User reaches the dashboard",
            "tags": ["REQ-1"],
            "links": [{"name": "BUG-1", "url": "https://example.test/BUG-1", "type": "issue"}],
            "manual": False,
            "parameters": [
                {
                    "name": "browser",
                    "value": "chrome",
                }
            ],
            "steps": [
                {
                    "type": "body",
                    "body": "Open login page",
                    "message": "Page loaded",
                    "trace": "body-step-trace",
                    "status": "passed",
                    "start": 1000,
                    "stop": 1200,
                },
                {
                    "type": "expected",
                    "body": "Dashboard is visible",
                    "message": "Expected outcome",
                    "status": "failed",
                    "start": 1200,
                    "stop": 1800,
                },
                {
                    "type": "attachment",
                    "status": "failed",
                    "start": 1800,
                    "stop": 2300,
                    "attachment": {
                        "name": "screenshot.txt",
                        "content_type": "text/plain",
                    },
                },
            ],
        },
        index=0,
    )

    assert upload_payload.test_case_id == "92"
    assert upload_payload.name == "Fallback manual result"
    assert upload_payload.full_name == "Fallback manual result"
    assert upload_payload.uuid is None
    assert upload_payload.history_id is None
    assert upload_payload.status is not None
    assert upload_payload.status.value.lower() == "failed"
    assert upload_payload.start == 1000
    assert upload_payload.stop == 2300
    assert upload_payload.message == "Observed a failure"
    assert upload_payload.trace == "stacktrace"
    assert upload_payload.description == "Longer operator notes"
    assert upload_payload.precondition == "Session started"
    assert upload_payload.expected_result == "User reaches the dashboard"
    assert upload_payload.labels is not None
    assert [(label.name, label.value) for label in upload_payload.labels] == [("tag", "REQ-1")]
    assert upload_payload.links is not None
    assert [(link.name, link.url, link.type) for link in upload_payload.links] == [
        ("BUG-1", "https://example.test/BUG-1", "issue")
    ]
    assert upload_payload.parameters is not None
    assert len(upload_payload.parameters) == 1
    assert upload_payload.parameters[0].name == "browser"
    assert upload_payload.parameters[0].value == "chrome"
    assert upload_payload.steps is not None
    assert len(upload_payload.steps) == 3

    body_step = upload_payload.steps[0].actual_instance
    assert body_step is not None
    assert body_step.type == "UploadTestResultBodyStepDto"
    assert body_step.body == "Open login page"
    assert body_step.message == "Page loaded"
    assert body_step.trace == "body-step-trace"

    expected_step = upload_payload.steps[1].actual_instance
    assert expected_step is not None
    assert expected_step.type == "UploadTestResultExpectedBodyStepDto"
    assert expected_step.body == "Dashboard is visible"
    assert expected_step.message == "Expected outcome"

    attachment_step = upload_payload.steps[2].actual_instance
    assert attachment_step is not None
    assert attachment_step.type == "UploadTestResultAttachmentStepDto"
    assert attachment_step.attachment.name == "screenshot.txt"
    assert attachment_step.attachment.content_type == "text/plain"


def test_build_upload_test_result_requires_status(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match=r"results\[0\]\.status is required"):
        service._build_upload_test_result({"test_case_id": 92}, index=0)


def test_build_upload_test_result_rejects_unsupported_upload_identities(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match=r"results\[0\]\.uuid is not supported"):
        service._build_upload_test_result({"test_case_id": 92, "status": "passed", "uuid": "external-id"}, index=0)


def test_build_upload_step_validation_paths(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match=r"results\[0\]\.steps\[0\] must be a dictionary"):
        service._build_upload_step("bad-step", result_index=0, step_index=0)  # type: ignore[arg-type]

    with pytest.raises(AllureValidationError, match=r"results\[0\]\.steps\[1\]\.type is required"):
        service._build_upload_step({}, result_index=0, step_index=1)

    with pytest.raises(AllureValidationError, match="attachment is required for attachment steps"):
        service._build_upload_step({"type": "attachment"}, result_index=0, step_index=2)

    with pytest.raises(AllureValidationError, match="must be one of: body, expected, attachment"):
        service._build_upload_step({"type": "mystery"}, result_index=0, step_index=3)


@pytest.mark.asyncio
async def test_submit_manual_test_results_maps_expected_attachment_steps_and_parameters(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(
        id=92,
        launch_id=13,
        test_case_id=92,
        name="Manual upload with evidence",
        full_name="Manual upload with evidence",
        manual=True,
    )
    mock_client.resolve_test_result.return_value = TestResultRowDto(
        id=92,
        name="Manual upload with evidence",
        test_case_id=92,
        status="failed",
    )
    mock_client.list_test_result_attachments.return_value = SimpleNamespace(
        content=[TestResultAttachmentRowDto.model_construct(entity="test_result", id=701, name="evidence.txt")],
        total_pages=1,
    )

    result = await service.submit_manual_test_results(
        45,
        results=[
            {
                "result_id": 92,
                "status": "failed",
                "start": 1000,
                "stop": 2000,
                "steps": [
                    {
                        "type": "body",
                        "body": "Open the error state",
                        "status": "failed",
                        "steps": [
                            {
                                "type": "expected",
                                "body": "Verify error banner",
                                "status": "passed",
                                "message": "Banner visible",
                            },
                            {
                                "type": "attachment",
                                "status": "failed",
                                "attachment": {"name": "evidence.txt"},
                            },
                        ],
                    },
                ],
                "parameters": [
                    {
                        "name": "browser",
                        "value": "chrome",
                    }
                ],
            }
        ],
    )

    resolve_payload = mock_client.resolve_test_result.await_args.args[1]
    execution = resolve_payload["execution"]
    assert isinstance(execution, dict)
    steps = execution["steps"]
    assert isinstance(steps, list)
    assert len(steps) == 1
    assert steps[0]["type"] == "body"
    expected_result_steps = steps[0]["expectedResultSteps"]
    assert expected_result_steps[0]["type"] == "expected_body"
    assert expected_result_steps[0]["body"] == "Verify error banner"
    assert expected_result_steps[1]["type"] == "attachment"
    assert expected_result_steps[1]["attachment"]["entity"] == "test_result"
    assert expected_result_steps[1]["attachment"]["name"] == "evidence.txt"
    assert expected_result_steps[1]["attachmentId"] == 701
    assert result.result_ids == [92]


@pytest.mark.asyncio
async def test_submit_manual_test_results_places_multiple_uploaded_step_attachments_in_one_resolve(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(id=92, manual=True)
    mock_client.resolve_test_result.return_value = TestResultRowDto(id=92)

    result = await service.submit_manual_test_results(
        45,
        results=[
            {
                "result_id": 92,
                "status": "failed",
                "steps": [
                    {
                        "type": "body",
                        "body": "Open page",
                        "status": "passed",
                        "steps": [
                            {"type": "expected", "body": "Page opens", "status": "passed"},
                            {"type": "attachment", "attachment_id": 701, "status": "passed"},
                        ],
                    },
                    {
                        "type": "body",
                        "body": "Click save",
                        "status": "failed",
                        "steps": [
                            {"type": "expected", "body": "Save succeeds", "status": "failed"},
                            {"type": "attachment", "attachment_id": 702, "status": "failed"},
                        ],
                    },
                ],
            }
        ],
    )

    payload = mock_client.resolve_test_result.await_args.args[1]
    execution = payload["execution"]
    assert isinstance(execution, dict)
    first, second = execution["steps"]
    assert [node["type"] for node in first["expectedResultSteps"]] == ["expected_body", "attachment"]
    assert [node["type"] for node in second["expectedResultSteps"]] == ["expected_body", "attachment"]
    assert first["expectedResultSteps"][1]["attachmentId"] == 701
    assert second["expectedResultSteps"][1]["attachmentId"] == 702
    assert first["expectedResultSteps"][1]["attachment"]["entity"] == "test_result"
    assert result.result_ids == [92]
    mock_client.create_test_result_attachments.assert_not_awaited()


@pytest.mark.asyncio
async def test_submit_manual_test_results_uploads_inline_evidence_before_resolving(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(id=92, manual=True)
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=703, name="step.png")
    ]
    mock_client.resolve_test_result.return_value = TestResultRowDto(id=92)

    await service.submit_manual_test_results(
        45,
        results=[
            {
                "result_id": 92,
                "status": "passed",
                "steps": [
                    {
                        "type": "body",
                        "body": "Open page",
                        "steps": [
                            {
                                "type": "attachment",
                                "status": "passed",
                                "attachment": {
                                    "name": "step.png",
                                    "content_type": "image/png",
                                    "content": "QQ==",
                                },
                            }
                        ],
                    }
                ],
            }
        ],
    )

    mock_client.create_test_result_attachments.assert_awaited_once_with(92, [("step.png", b"A")])
    attachment = mock_client.resolve_test_result.await_args.args[1]["execution"]["steps"][0]["expectedResultSteps"][0]
    assert attachment["attachmentId"] == 703


@pytest.mark.asyncio
async def test_submit_manual_test_results_rejects_ambiguous_attachment_before_upload_or_resolve(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(id=92, manual=True)
    mock_client.list_test_result_attachments.return_value = SimpleNamespace(
        content=[
            TestResultAttachmentRowDto.model_construct(entity="test_result", id=701, name="step.png"),
            TestResultAttachmentRowDto.model_construct(entity="test_result", id=702, name="step.png"),
        ],
        total_pages=1,
    )

    with pytest.raises(AllureValidationError, match="ambiguous"):
        await service.submit_manual_test_results(
            45,
            results=[
                {
                    "result_id": 92,
                    "status": "passed",
                    "steps": [
                        {
                            "type": "body",
                            "steps": [{"type": "attachment", "attachment": {"name": "step.png"}}],
                        }
                    ],
                }
            ],
        )

    mock_client.create_test_result_attachments.assert_not_awaited()
    mock_client.resolve_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_submit_manual_test_results_rejects_attachment_step_without_metadata(service: LaunchService) -> None:
    service._client.create_test_result.return_value = TestResultDto(id=999, name="Manual login test")
    with pytest.raises(AllureValidationError, match="attachment steps require result_id"):
        await service.submit_manual_test_results(
            44,
            results=[
                {
                    "launch_id": 12,
                    "test_case_id": 91,
                    "name": "Manual login test",
                    "status": "failed",
                    "steps": [
                        {
                            "type": "attachment",
                            "status": "failed",
                        }
                    ],
                }
            ],
        )


@pytest.mark.asyncio
async def test_add_test_result_attachment_prepares_base64_file(service: LaunchService, mock_client: MagicMock) -> None:
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=1001, name="evidence.txt")
    ]

    result = await service.add_test_result_attachment(
        test_result_id=77,
        attachment={
            "name": "evidence.txt",
            "content_type": "text/plain",
            "content": "QQ==",
        },
    )

    assert result.file_names == ["evidence.txt"]
    assert result.attachment_ids == [1001]
    assert result.status_code == 200
    mock_client.create_test_result_attachments.assert_awaited_once_with(77, [("evidence.txt", b"A")])


@pytest.mark.asyncio
async def test_add_test_result_attachment_maps_missing_test_result(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.create_test_result_attachments.side_effect = AllureNotFoundError(
        "missing",
        status_code=404,
        response_body="{}",
    )

    with pytest.raises(AllureNotFoundError, match="Test result ID 77 not found"):
        await service.add_test_result_attachment(
            test_result_id=77,
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attachment", "message"),
    [
        (
            {
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
                "url": "https://example.com/evidence.txt",
            },
            "Cannot specify both 'content' and 'url'",
        ),
        (
            {
                "name": "evidence.bin",
                "content_type": "application/octet-stream",
                "content": "QQ==",
            },
            "is not allowed or supported",
        ),
    ],
)
async def test_add_test_result_attachment_validation_paths(
    service: LaunchService,
    attachment: dict[str, str],
    message: str,
) -> None:
    with pytest.raises(AllureValidationError, match=message):
        await service.add_test_result_attachment(test_result_id=77, attachment=attachment)


@pytest.mark.asyncio
async def test_add_test_step_attachment_resolves_manual_attachment_step_by_name(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(
        id=55,
        name="Manual Result",
        full_name="Manual Result",
        test_case_id=501,
    )
    mock_client.get_test_result_execution_raw.return_value = {
        "steps": [
            {
                "type": "body",
                "body": "manual-step.txt",
                "status": "failed",
            }
        ]
    }
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=701, name="manual-step.txt")
    ]

    result = await service.add_test_step_attachment(
        test_result_id=55,
        step_name="manual-step.txt",
        status="passed",
        attachment={
            "name": "manual-step.txt",
            "content_type": "text/plain",
            "content": "QQ==",
        },
    )

    assert result.target_id == 701
    mock_client.create_test_result_attachments.assert_awaited_once_with(55, [("manual-step.txt", b"A")])
    mock_client.resolve_test_result.assert_awaited_once()
    payload = mock_client.resolve_test_result.await_args.args[1]
    assert payload["status"] == "passed"
    assert payload["execution"]["steps"][0]["expectedResultSteps"][-1]["attachmentId"] == 701
    mock_client.patch_test_result.assert_not_awaited()
    mock_client.add_test_fixture_attachment.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_test_step_attachment_rejects_completed_result_before_upload(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(id=55, status="passed")

    with pytest.raises(AllureValidationError, match="already resolved"):
        await service.add_test_step_attachment(
            test_result_id=55,
            step_index=0,
            status="passed",
            attachment={"name": "evidence.png", "content_type": "image/png", "content": "QQ=="},
        )

    mock_client.create_test_result_attachments.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_test_step_attachment_requires_unambiguous_manual_step_selection(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(
        id=55,
        name="Manual Result",
        full_name="Manual Result",
    )
    mock_client.get_test_result_execution_raw.return_value = {
        "steps": [
            {"name": "manual-step.txt"},
            {"name": "manual-step-2.txt"},
        ]
    }

    with pytest.raises(AllureValidationError, match="Attachment step selection is ambiguous"):
        await service.add_test_step_attachment(
            test_result_id=55,
            status="passed",
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_add_test_step_attachment_rejects_template_only_step_name(
    service: LaunchService, mock_client: MagicMock
) -> None:
    """Runtime steps are authoritative: test-case step names are not selectable."""
    mock_client.get_test_result.return_value = TestResultDto(
        id=55,
        name="Manual Result",
        full_name="Manual Result",
        test_case_id=901,
    )
    mock_client.get_test_result_execution_raw.return_value = {"steps": [{"status": "failed"}]}
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[_scenario_body_step("Open app")])
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=702, name="evidence.txt")
    ]

    with pytest.raises(AllureNotFoundError, match="No step named 'Open app' found"):
        await service.add_test_step_attachment(
            test_result_id=55,
            step_name="Open app",
            status="passed",
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_add_test_step_attachment_resolve_preserves_execution_tree_and_expected_result_children(
    service: LaunchService, mock_client: MagicMock
) -> None:
    """The scenario PATCH round-trips node types and existing attachment references."""
    mock_client.get_test_result.return_value = TestResultDto(
        id=55,
        name="Manual Result",
        full_name="Manual Result",
        test_case_id=501,
    )
    mock_client.get_test_result_execution_raw.return_value = {
        "steps": [
            {
                "type": "body",
                "body": "Observe the login form",
                "status": "passed",
                "expectedResultSteps": [
                    {"type": "expected_body", "body": "No language picker is displayed", "status": "passed"},
                    {
                        "type": "attachment",
                        "attachment": {"id": 2873028, "name": "step-01.png", "contentType": "image/png"},
                        "attachmentId": 2873028,
                    },
                ],
            }
        ]
    }
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=2873029, name="step-02.png")
    ]

    result = await service.add_test_step_attachment(
        test_result_id=55,
        step_index=0,
        status="passed",
        attachment={
            "name": "step-02.png",
            "content_type": "image/png",
            "content": "QQ==",
        },
    )

    assert result.target_id == 2873029
    mock_client.resolve_test_result.assert_awaited_once()
    payload = mock_client.resolve_test_result.await_args.args[1]
    step_payload = payload["execution"]["steps"][0]
    assert step_payload["type"] == "body"
    assert step_payload["expectedResultSteps"][0]["type"] == "expected_body"
    assert step_payload["expectedResultSteps"][1]["type"] == "attachment"
    assert step_payload["expectedResultSteps"][1]["attachmentId"] == 2873028
    new_attachment = step_payload["expectedResultSteps"][2]
    assert new_attachment["type"] == "attachment"
    assert new_attachment["attachmentId"] == 2873029
    assert new_attachment["attachment"]["id"] == 2873029
    assert "attachments" not in step_payload
    mock_client.patch_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_test_step_attachment_selects_nested_attachment_step_by_id(
    service: LaunchService, mock_client: MagicMock
) -> None:
    """An attachment ID on a nested attachment node selects that node."""
    mock_client.get_test_result.return_value = TestResultDto(
        id=55,
        name="Manual Result",
        full_name="Manual Result",
        test_case_id=501,
    )
    mock_client.get_test_result_execution_raw.return_value = {
        "steps": [
            {
                "type": "body",
                "body": "Observe the login form",
                "status": "passed",
                "expectedResultSteps": [
                    {
                        "type": "attachment",
                        "attachment": {"id": 701, "name": "step-01.png", "contentType": "image/png"},
                        "attachmentId": 701,
                    },
                ],
            }
        ]
    }
    mock_client.create_test_result_attachments.return_value = [
        TestResultAttachmentRowDto.model_construct(entity="test_result", id=702, name="step-02.png")
    ]

    result = await service.add_test_step_attachment(
        test_result_id=55,
        attachment_id=701,
        status="passed",
        attachment={
            "name": "step-02.png",
            "content_type": "image/png",
            "content": "QQ==",
        },
    )

    assert result.target_id == 702
    mock_client.resolve_test_result.assert_awaited_once()
    payload = mock_client.resolve_test_result.await_args.args[1]
    expected_result_steps = payload["execution"]["steps"][0]["expectedResultSteps"]
    assert [step["attachmentId"] for step in expected_result_steps] == [701, 702]
    mock_client.patch_test_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_test_step_attachment_maps_missing_manual_test_result(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.side_effect = AllureNotFoundError(
        "missing",
        status_code=404,
        response_body="{}",
    )

    with pytest.raises(AllureNotFoundError, match="Test result ID 55 not found"):
        await service.add_test_step_attachment(
            test_result_id=55,
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_add_test_step_attachment_maps_missing_attachment_slot(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result.return_value = TestResultDto(id=55, name="Manual Result", full_name="Manual Result")
    mock_client.get_test_result_execution_raw.return_value = {"steps": [{"name": "manual-step.txt"}]}

    with pytest.raises(AllureValidationError, match="step_index 1 is out of range"):
        await service.add_test_step_attachment(
            test_result_id=55,
            step_index=1,
            status="passed",
            attachment={
                "name": "manual-step.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_add_test_step_attachment_rejects_mixed_manual_and_fixture_selectors(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="Specify either manual step selectors"):
        await service.add_test_step_attachment(
            test_result_id=55,
            step_index=0,
            fixture_result_id=501,
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_add_test_step_attachment_resolves_fixture_fallback_by_name(
    service: LaunchService, mock_client: MagicMock
) -> None:
    mock_client.get_test_result_fixtures.return_value = [
        TestFixtureResultV2Dto(id=501, name="After screenshot", type="after")
    ]
    mock_client.add_test_fixture_attachment.return_value = 202

    result = await service.add_test_step_attachment(
        test_result_id=55,
        fixture_name="After screenshot",
        fixture_type="after",
        attachment={
            "name": "evidence.txt",
            "content_type": "text/plain",
            "content": "QQ==",
        },
    )

    assert result.target_id == 501
    mock_client.add_test_fixture_attachment.assert_awaited_once_with(501, [("evidence.txt", b"A")])


@pytest.mark.asyncio
async def test_add_test_step_attachment_rejects_invalid_fixture_type(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="fixture_type must be 'before' or 'after'"):
        await service.add_test_step_attachment(
            test_result_id=55,
            fixture_name="After screenshot",
            fixture_type="during",
            attachment={
                "name": "evidence.txt",
                "content_type": "text/plain",
                "content": "QQ==",
            },
        )


@pytest.mark.asyncio
async def test_build_manual_step_attachment_resolve_payload_preserves_full_v2_tree(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    test_result = TestResultDto(id=55, status="failed", start=1000, stop=2500, duration=1500)
    mock_client.get_test_result_execution_raw.return_value = {
        "showMessage": False,
        "steps": [
            {
                "type": "body",
                "body": "Select tenant",
                "bodyJson": {"type": "doc", "content": []},
                "expectedResultSteps": [
                    {"type": "expected_body", "body": "Login form", "steps": [], "status": "passed"},
                    {
                        "type": "attachment",
                        "attachment": {"id": 701, "name": "step-01.png", "entity": "test_result"},
                        "attachmentId": 701,
                        "status": "skipped",
                        "steps": [],
                    },
                ],
                "steps": [{"type": "body", "body": "Nested action", "steps": []}],
                "status": "failed",
                "start": 1000,
                "stop": 2500,
                "duration": 1500,
            }
        ],
    }

    payload = await service._build_manual_step_attachment_resolve_payload(
        test_result=test_result,
        attachment_row=TestResultAttachmentRowDto.model_construct(entity="test_result", id=702, name="step-02.png"),
        attachment_id=None,
        step_name=None,
        step_index=0,
        status="failed",
    )

    assert payload["status"] == "failed"
    assert payload["start"] == 1000
    assert payload["stop"] == 2500
    execution = payload["execution"]
    assert isinstance(execution, dict)
    assert execution["showMessage"] is False
    step = execution["steps"][0]
    assert step["bodyJson"] == {"type": "doc", "content": []}
    assert step["steps"] == [{"type": "body", "body": "Nested action", "steps": []}]
    expected_result_steps = step["expectedResultSteps"]
    assert [node["type"] for node in expected_result_steps] == [
        "expected_body",
        "attachment",
        "attachment",
    ]
    assert expected_result_steps[1]["attachmentId"] == 701
    assert expected_result_steps[2]["attachmentId"] == 702
    assert expected_result_steps[2]["attachment"]["id"] == 702
    assert "attachments" not in step


def test_select_manual_execution_body_validates_attachment_and_body_targets(service: LaunchService) -> None:
    steps = [
        {
            "type": "body",
            "body": "Capture evidence",
            "expectedResultSteps": [
                {
                    "type": "attachment",
                    "attachment": {"id": 701, "name": "first.png"},
                    "attachmentId": 701,
                    "steps": [],
                }
            ],
            "steps": [],
        }
    ]

    assert (
        service._select_manual_execution_body(
            steps, test_result_id=55, attachment_id=701, step_name=None, step_index=None
        )
        is steps[0]
    )
    assert (
        service._select_manual_execution_body(
            steps, test_result_id=55, attachment_id=None, step_name="Capture evidence", step_index=None
        )
        is steps[0]
    )
    with pytest.raises(AllureNotFoundError, match="Attachment step ID 999 not found"):
        service._select_manual_execution_body(
            steps, test_result_id=55, attachment_id=999, step_name=None, step_index=None
        )
    with pytest.raises(AllureValidationError, match="step_index must be a non-negative integer"):
        service._select_manual_execution_body(
            steps, test_result_id=55, attachment_id=None, step_name=None, step_index=-1
        )


@pytest.mark.asyncio
async def test_resolve_manual_step_attachment_target_supports_all_selectors(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.get_test_result_execution.return_value = _manual_execution_with_steps(
        _attachment_step(701, "First evidence"),
        _attachment_step(702, "Second evidence"),
    )

    by_id = await service._resolve_manual_step_attachment_target(
        test_result_id=55,
        attachment_id=702,
        step_name=None,
        step_index=None,
    )
    by_index = await service._resolve_manual_step_attachment_target(
        test_result_id=55,
        attachment_id=None,
        step_name=None,
        step_index=0,
    )
    by_name = await service._resolve_manual_step_attachment_target(
        test_result_id=55,
        attachment_id=None,
        step_name="Second evidence",
        step_index=None,
    )

    assert by_id.attachment_id == 702
    assert by_id.step_index == 1
    assert by_id.name == "Second evidence"
    assert by_index.attachment_id == 701
    assert by_index.step_index == 0
    assert by_name.attachment_id == 702


@pytest.mark.asyncio
async def test_resolve_manual_step_attachment_target_without_selector_requires_single_attachment_step(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.get_test_result_execution.return_value = _manual_execution_with_steps(
        _attachment_step(701, "Only evidence")
    )

    target = await service._resolve_manual_step_attachment_target(
        test_result_id=55,
        attachment_id=None,
        step_name=None,
        step_index=None,
    )

    assert target.attachment_id == 701
    assert target.step_index == 0
    assert target.name == "Only evidence"


@pytest.mark.asyncio
async def test_resolve_manual_step_attachment_target_validation_errors(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.get_test_result_execution.return_value = _manual_execution_with_steps(
        _body_step("Not an attachment step"),
        _attachment_step(701, "Shared evidence"),
        _attachment_step(702, "Shared evidence"),
    )

    with pytest.raises(AllureNotFoundError, match="Attachment step ID 999 not found"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=999,
            step_name=None,
            step_index=None,
        )

    with pytest.raises(AllureValidationError, match="step_index must be a non-negative integer"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name=None,
            step_index=-1,
        )

    with pytest.raises(AllureValidationError, match="step_index 10 is out of range"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name=None,
            step_index=10,
        )

    with pytest.raises(AllureValidationError, match="Step at index 0 is not an attachment step"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name=None,
            step_index=0,
        )

    with pytest.raises(AllureNotFoundError, match="No attachment step named 'Missing' found"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name="Missing",
            step_index=None,
        )

    with pytest.raises(AllureValidationError, match=r"Provide attachment_id or step_index\."):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name="Shared evidence",
            step_index=None,
        )

    with pytest.raises(AllureValidationError, match=r"Provide attachment_id, step_name, or step_index\."):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name=None,
            step_index=None,
        )


@pytest.mark.asyncio
async def test_resolve_manual_step_attachment_target_without_attachment_steps_raises_not_found(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    mock_client.get_test_result_execution.return_value = _manual_execution_with_steps(_body_step("Only body step"))

    with pytest.raises(AllureNotFoundError, match="has no attachment steps"):
        await service._resolve_manual_step_attachment_target(
            test_result_id=55,
            attachment_id=None,
            step_name=None,
            step_index=None,
        )


def test_manual_step_attachment_target_from_step_ignores_non_attachment_or_missing_ids() -> None:
    assert LaunchService._manual_step_attachment_target_from_step(_body_step("Only body step"), step_index=0) is None

    unresolved_attachment = TestResultScenarioV2DtoStepsInner.model_construct(
        actual_instance=TestResultAttachmentStepDto.model_construct(
            type="TestResultAttachmentStepDto",
            attachment_id=0,
        )
    )
    assert LaunchService._manual_step_attachment_target_from_step(unresolved_attachment, step_index=1) is None


@pytest.mark.asyncio
async def test_test_result_lookup_wrappers_map_not_found_errors(
    service: LaunchService,
    mock_client: MagicMock,
) -> None:
    not_found = AllureNotFoundError("missing", status_code=404, response_body="{}")
    mock_client.get_test_result.side_effect = not_found
    mock_client.get_test_result_execution.side_effect = not_found
    mock_client.get_test_result_execution_raw.side_effect = not_found
    mock_client.get_test_case_scenario.side_effect = not_found

    with pytest.raises(AllureNotFoundError, match="Test result ID 55 not found"):
        await service._get_test_result_or_raise(55)

    with pytest.raises(AllureNotFoundError, match="Test result ID 55 not found"):
        await service._get_test_result_execution_or_raise(55)

    with pytest.raises(AllureNotFoundError, match="Test result ID 55 not found"):
        await service._get_test_result_execution_raw_or_raise(55, v2=True)

    with pytest.raises(AllureNotFoundError, match="Test case ID 901 not found"):
        await service._get_test_case_scenario_or_raise(901)


def test_attachment_helper_validation_edges(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="attachment must be a dictionary"):
        service._normalize_attachment_metadata("bad")  # type: ignore[arg-type]

    with pytest.raises(AllureValidationError, match=r"attachment\.content_type is required"):
        service._normalize_attachment_metadata({"name": "evidence.txt"})

    with pytest.raises(AllureValidationError, match=r"attachment\.url is required"):
        service._validate_attachment_url(None)

    with pytest.raises(AllureValidationError, match="Attachment URL must use http or https"):
        service._validate_attachment_url("ftp://example.com/evidence.txt")

    with pytest.raises(AllureValidationError, match="Attachment URL must include a hostname"):
        service._validate_attachment_url("https:///evidence.txt")

    with pytest.raises(AllureValidationError, match="must not target localhost or local network hostnames"):
        service._validate_attachment_url("https://localhost/evidence.txt")

    assert service._validate_attachment_url("https://8.8.8.8/evidence.txt") == "https://8.8.8.8/evidence.txt"
    service._validate_attachment_download_response(
        _StreamingResponse(url="https://example.com/evidence.txt", headers={"Content-Length": "oops"})
    )


@pytest.mark.asyncio
async def test_downloaded_attachment_content_rejects_stream_overflow(
    service: LaunchService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.services.launch_service.MAX_ATTACHMENT_SIZE", 4)

    with pytest.raises(AllureValidationError, match="Attachment size exceeds limit"):
        await service._read_downloaded_attachment_content(
            _StreamingResponse(url="https://example.com/evidence.txt", chunks=[b"abc", b"de"])
        )


@pytest.mark.asyncio
async def test_prepare_attachment_file_requires_name(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match=r"attachment\.name is required"):
        await service._prepare_attachment_file(
            {
                "content_type": "text/plain",
                "content": "QQ==",
            }
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attachment", "message"),
    [
        (
            {
                "content_type": "text/plain",
                "content": "not-base64**",
            },
            "Invalid base64 content",
        ),
        (
            {
                "name": "evidence.txt",
                "content_type": "text/plain",
            },
            "Attachment must have either 'content' or 'url'",
        ),
    ],
)
async def test_retrieve_attachment_content_validation_paths(
    service: LaunchService,
    attachment: dict[str, str],
    message: str,
) -> None:
    with pytest.raises(AllureValidationError, match=message):
        await service._retrieve_attachment_content(attachment)


class _AsyncClientSuccess:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_AsyncClientSuccess":
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def stream(self, method: str, url: str, *, follow_redirects: bool, timeout: float) -> "_AsyncStreamContext":
        assert method == "GET"
        assert follow_redirects is False
        assert timeout == 10.0
        return _AsyncStreamContext(_StreamingResponse(url=url, chunks=[b"evidence"]))


class _AsyncClientHTTPError:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_AsyncClientHTTPError":
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def stream(self, method: str, url: str, *, follow_redirects: bool, timeout: float) -> "_AsyncStreamContext":
        assert method == "GET"
        assert follow_redirects is False
        assert timeout == 10.0
        return _AsyncStreamContext(_StreamingResponse(url=url, status_code=502))


class _AsyncStreamContext:
    def __init__(self, response: "_StreamingResponse") -> None:
        self._response = response

    async def __aenter__(self) -> "_StreamingResponse":
        return self._response

    async def __aexit__(self, *_args: object) -> None:
        return None


class _StreamingResponse:
    def __init__(
        self,
        *,
        url: str,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        chunks: list[bytes] | None = None,
    ) -> None:
        self.request = httpx.Request("GET", url)
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks or []

    @property
    def is_redirect(self) -> bool:
        return 300 <= self.status_code < 400

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            response = httpx.Response(self.status_code, request=self.request)
            raise httpx.HTTPStatusError("http error", request=self.request, response=response)

    async def aiter_bytes(self):
        for chunk in self._chunks:
            yield chunk


@pytest.mark.asyncio
async def test_retrieve_attachment_content_downloads_from_url(
    service: LaunchService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.services.launch_service.httpx.AsyncClient", _AsyncClientSuccess)

    content = await service._retrieve_attachment_content({"url": "https://example.com/evidence.txt"})

    assert content == b"evidence"


@pytest.mark.asyncio
async def test_retrieve_attachment_content_maps_http_status_errors(
    service: LaunchService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.services.launch_service.httpx.AsyncClient", _AsyncClientHTTPError)

    with pytest.raises(AllureValidationError, match="HTTP 502"):
        await service._retrieve_attachment_content({"url": "https://example.com/evidence.txt"})


@pytest.mark.asyncio
async def test_retrieve_attachment_content_rejects_private_ip_targets(service: LaunchService) -> None:
    with pytest.raises(AllureValidationError, match="private, loopback, or reserved IP ranges"):
        await service._retrieve_attachment_content({"url": "http://127.0.0.1/evidence.txt"})


@pytest.mark.asyncio
async def test_retrieve_attachment_content_rejects_redirects(
    service: LaunchService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _AsyncClientRedirect:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_AsyncClientRedirect":
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        def stream(self, method: str, url: str, *, follow_redirects: bool, timeout: float) -> _AsyncStreamContext:
            assert method == "GET"
            assert follow_redirects is False
            assert timeout == 10.0
            return _AsyncStreamContext(
                _StreamingResponse(
                    url=url,
                    status_code=302,
                    headers={"Location": "https://redirected.example.com/file.txt"},
                )
            )

    monkeypatch.setattr("src.services.launch_service.httpx.AsyncClient", _AsyncClientRedirect)

    with pytest.raises(AllureValidationError, match="redirects are not allowed"):
        await service._retrieve_attachment_content({"url": "https://example.com/evidence.txt"})


@pytest.mark.asyncio
async def test_retrieve_attachment_content_rejects_oversized_remote_payload_by_header(
    service: LaunchService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _AsyncClientOversized:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_AsyncClientOversized":
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        def stream(self, method: str, url: str, *, follow_redirects: bool, timeout: float) -> _AsyncStreamContext:
            assert method == "GET"
            assert follow_redirects is False
            assert timeout == 10.0
            return _AsyncStreamContext(
                _StreamingResponse(
                    url=url,
                    headers={"Content-Length": str(10 * 1024 * 1024 + 1)},
                    chunks=[b"ignored"],
                )
            )

    monkeypatch.setattr("src.services.launch_service.httpx.AsyncClient", _AsyncClientOversized)

    with pytest.raises(AllureValidationError, match="exceeds limit"):
        await service._retrieve_attachment_content({"url": "https://example.com/evidence.txt"})
