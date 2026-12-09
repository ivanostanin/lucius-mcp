from unittest.mock import AsyncMock, MagicMock

import pytest

from src.client import (
    AllureClient,
    PageTestCaseDto,
    TestCaseAttachmentRowDto,
    TestCaseDto,
    TestCaseDtoWithCF,
    TestCaseScenarioV2Dto,
)
from src.client.client import StepWithExpected
from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError, TestCaseNotFoundError
from src.client.generated.models.attachment_step_dto import AttachmentStepDto
from src.client.generated.models.custom_field_dto import CustomFieldDto
from src.client.generated.models.custom_field_value_with_cf_dto import CustomFieldValueWithCfDto
from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto
from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner
from src.client.generated.models.shared_step_step_dto import SharedStepStepDto
from src.client.generated.models.test_tag_dto import TestTagDto
from src.services.search_service import SearchQueryParser, SearchService, TestCaseDetails
from src.tools.search import (
    _format_search_results,
    _format_test_case_details,
    _format_test_case_list,
    _serialize_test_case_details,
)
from src.utils.aql import normalize_aql


@pytest.fixture
def mock_client() -> AllureClient:
    client = MagicMock(spec=AllureClient)
    client.list_test_cases = AsyncMock()
    client.get_test_case = AsyncMock()
    client.get_test_case_scenario = AsyncMock()
    client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))
    client.get_project.return_value = 123
    return client


@pytest.fixture
def service(mock_client: AllureClient) -> SearchService:
    return SearchService(client=mock_client)


@pytest.mark.asyncio
async def test_get_test_case_details_returns_case_and_scenario(
    service: SearchService, mock_client: AllureClient
) -> None:
    test_case = TestCaseDto(id=123, name="Login", description="d")
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=test_case)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    attachment = TestCaseAttachmentRowDto(entity="TestCaseAttachmentRowDto", id=15, name="evidence.txt")
    mock_client.list_test_case_attachments = AsyncMock(
        return_value=PageTestCaseAttachmentRowDto(content=[attachment], last=True)
    )

    details = await service.get_test_case_details(123)

    assert isinstance(details, TestCaseDetails)
    assert details.test_case.id == 123
    assert details.scenario is scenario
    assert details.attachments == (attachment,)
    mock_client.get_test_case.assert_awaited_once_with(123)
    mock_client.get_test_case_scenario.assert_awaited_once_with(123)
    mock_client.get_test_case_scenario_from_last_result.assert_awaited_once_with(123)
    assert details.steps_source == "scenario"
    mock_client.list_test_case_attachments.assert_awaited_once_with(123, page=0, size=100)


@pytest.mark.asyncio
async def test_get_test_case_details_maps_not_found(service: SearchService, mock_client: AllureClient) -> None:
    mock_client.get_test_case = AsyncMock(side_effect=AllureNotFoundError("nf"))
    mock_client.get_test_case_scenario = AsyncMock()

    with pytest.raises(TestCaseNotFoundError):
        await service.get_test_case_details(999)

    mock_client.get_test_case.assert_awaited_once_with(999)
    mock_client.get_test_case_scenario.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_test_case_details_validates_id(service: SearchService) -> None:
    with pytest.raises(AllureValidationError, match="Test case ID must be a positive integer"):
        await service.get_test_case_details(0)


def test_format_test_case_details_handles_fields_and_steps() -> None:
    tc = TestCaseDtoWithCF(
        id=1,
        name="Login",
        description="Desc",
        precondition="Pre",
        tags=[],
    )
    # Simulate nested steps using simple objects to bypass generated validation
    from types import SimpleNamespace

    class SimpleStep(SimpleNamespace):
        def __init__(self, body: str, expected: str | None = None, steps: list | None = None) -> None:
            super().__init__(body=body, expected=expected, steps=steps or [])

    child = SimpleStep("Sub-step", "Outcome")
    parent = SimpleStep("Do X", "See Y", steps=[child])

    scenario = SimpleNamespace(
        steps=[parent],
        attachments=[SimpleNamespace(id=10, name="log.txt", content_type="text/plain", content_length=12)],
    )
    tc.custom_fields = [CustomFieldValueWithCfDto(custom_field=CustomFieldDto(name="Layer"), name="UI")]
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    text = _format_test_case_details(details, base_url="https://example.com", project_id=1)

    assert "Test Case #1: Login" in text
    assert "Test Case URL: https://example.com/project/1/test-cases/1" in text
    assert "Description" in text
    assert "Preconditions" in text
    assert "1. Do X → See Y" in text
    assert "1.1. Sub-step → Outcome" in text
    assert "Custom Fields" in text
    assert "Layer=UI" in text
    assert "Attachments" in text
    assert "log.txt" in text
    assert "id: 10" in text
    assert "content type: text/plain" in text
    assert "content length: 12" in text
    assert "Call prepare_attachment_download" not in text


def test_format_test_case_details_handles_direct_shared_step_nodes() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Login", tags=[])
    shared_step = SharedStepStepDto.model_construct(type="SharedStepStepDto", shared_step_id=42)
    scenario = TestCaseScenarioV2Dto.model_construct(steps=[shared_step])
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    text = _format_test_case_details(details, base_url="https://example.com", project_id=7)

    assert "[Shared Step] ID: 42" in text
    assert "https://example.com/project/7/shared-steps/42" in text


def test_serialize_test_case_details_uses_consistent_shared_step_payloads() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Login", tags=[])
    shared_step = SharedStepStepDto.model_construct(type="SharedStepStepDto", shared_step_id=42)
    child = {"body": "Click login"}
    scenario = TestCaseScenarioV2Dto.model_construct(steps=[{"sharedStepId": 42, "steps": [child]}, shared_step])
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    payload = _serialize_test_case_details(details, base_url="", project_id=7)

    assert payload["steps"] == [
        {
            "index": 1,
            "type": "shared_step",
            "shared_step_id": 42,
            "steps": [{"index": 1, "action": "Click login"}],
        },
        {
            "index": 2,
            "type": "shared_step",
            "shared_step_id": 42,
        },
    ]


def _body_step(
    body: str, *, expected: str | None = None, steps: list[SharedStepScenarioDtoStepsInner] | None = None
) -> SharedStepScenarioDtoStepsInner:
    return SharedStepScenarioDtoStepsInner(
        actual_instance=StepWithExpected.model_construct(
            type="BodyStepDto", body=body, body_json=None, expected_result=expected, steps=steps or None
        )
    )


def test_serialize_test_case_details_returns_the_whole_tree_of_nested_steps() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Login", tags=[])
    scenario = TestCaseScenarioV2Dto.model_construct(
        steps=[
            _body_step(
                "Open the page",
                steps=[
                    _body_step("Click the menu", expected="Menu opens", steps=[_body_step("Hover the icon")]),
                    _body_step("Scroll down"),
                ],
            ),
            _body_step("Check the title"),
        ]
    )
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    payload = _serialize_test_case_details(details, base_url="", project_id=7)

    assert payload["steps"] == [
        {
            "index": 1,
            "action": "Open the page",
            "steps": [
                {
                    "index": 1,
                    "action": "Click the menu",
                    "expected": "Menu opens",
                    "steps": [{"index": 1, "action": "Hover the icon"}],
                },
                {"index": 2, "action": "Scroll down"},
            ],
        },
        {"index": 2, "action": "Check the title"},
    ]


def test_serialize_test_case_details_nests_regular_steps_inside_shared_steps() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Login", tags=[])
    scenario = TestCaseScenarioV2Dto.model_construct(
        steps=[{"sharedStepId": 42, "steps": [{"body": "Click login", "steps": [{"body": "Type the password"}]}]}]
    )
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    payload = _serialize_test_case_details(details, base_url="", project_id=7)

    assert payload["steps"] == [
        {
            "index": 1,
            "type": "shared_step",
            "shared_step_id": 42,
            "steps": [{"index": 1, "action": "Click login", "steps": [{"index": 1, "action": "Type the password"}]}],
        }
    ]


def test_serialize_test_case_details_json_tree_matches_plain_numbering() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Login", tags=[])
    scenario = TestCaseScenarioV2Dto.model_construct(
        steps=[_body_step("A", steps=[_body_step("B", steps=[_body_step("C")]), _body_step("D")]), _body_step("E")]
    )
    details = TestCaseDetails(test_case=tc, scenario=scenario)

    def walk(steps: list[dict[str, object]], prefix: str = "") -> list[str]:
        lines: list[str] = []
        for step in steps:
            number = f"{prefix}{step['index']}"
            lines.append(f"{number}. {step['action']}")
            lines.extend(walk(step.get("steps") or [], f"{number}."))  # type: ignore[arg-type]
        return lines

    payload = _serialize_test_case_details(details, base_url="", project_id=7)
    plain = [line for line in _format_test_case_details(details).splitlines() if line[:1].isdigit()]

    assert walk(payload["steps"]) == plain == ["1. A", "1.1. B", "1.1.1. C", "1.2. D", "2. E"]  # type: ignore[arg-type]


def _three_level_details() -> TestCaseDetails:
    scenario = TestCaseScenarioV2Dto.model_construct(
        steps=[
            _body_step("A", steps=[_body_step("B", steps=[_body_step("C"), _body_step("C2")]), _body_step("D")]),
            _body_step("E"),
        ]
    )
    return TestCaseDetails(test_case=TestCaseDtoWithCF(id=1, name="Login", tags=[]), scenario=scenario)


def test_serialize_test_case_details_cuts_the_tree_at_depth_and_reports_what_it_omits() -> None:
    details = _three_level_details()

    top_only = _serialize_test_case_details(details, base_url="", project_id=7, depth=1)
    two_levels = _serialize_test_case_details(details, base_url="", project_id=7, depth=2)
    all_levels = _serialize_test_case_details(details, base_url="", project_id=7, depth=3)

    assert top_only["steps"] == [{"index": 1, "action": "A", "omitted_steps": 2}, {"index": 2, "action": "E"}]
    assert two_levels["steps"] == [
        {
            "index": 1,
            "action": "A",
            "steps": [
                {"index": 1, "action": "B", "omitted_steps": 2},
                {"index": 2, "action": "D"},
            ],
        },
        {"index": 2, "action": "E"},
    ]
    assert all_levels["steps"] == _serialize_test_case_details(details, base_url="", project_id=7)["steps"]
    assert "omitted_steps" not in str(all_levels["steps"])


def test_serialize_test_case_details_counts_a_shared_step_as_a_level() -> None:
    scenario = TestCaseScenarioV2Dto.model_construct(
        steps=[{"sharedStepId": 42, "steps": [{"body": "Click login", "steps": [{"body": "Type the password"}]}]}]
    )
    details = TestCaseDetails(test_case=TestCaseDtoWithCF(id=1, name="Login", tags=[]), scenario=scenario)

    top_only = _serialize_test_case_details(details, base_url="", project_id=7, depth=1)
    two_levels = _serialize_test_case_details(details, base_url="", project_id=7, depth=2)

    assert top_only["steps"] == [{"index": 1, "type": "shared_step", "shared_step_id": 42, "omitted_steps": 1}]
    assert two_levels["steps"] == [
        {
            "index": 1,
            "type": "shared_step",
            "shared_step_id": 42,
            "steps": [{"index": 1, "action": "Click login", "omitted_steps": 1}],
        }
    ]


def test_format_test_case_details_cuts_the_tree_at_depth_and_says_what_it_omits() -> None:
    details = _three_level_details()

    def step_lines(depth: int | None) -> list[str]:
        text = _format_test_case_details(details, depth=depth)
        return [line for line in text.splitlines() if line[:1].isdigit()]

    assert step_lines(1) == ["1. A [2 nested steps not shown, raise depth]", "2. E"]
    assert step_lines(2) == ["1. A", "1.1. B [2 nested steps not shown, raise depth]", "1.2. D", "2. E"]
    assert step_lines(3) == step_lines(None) == ["1. A", "1.1. B", "1.1.1. C", "1.1.2. C2", "1.2. D", "2. E"]


def test_serialize_test_case_details_resolves_attachment_step_metadata() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Evidence", tags=[])
    attachment_step = AttachmentStepDto(type="AttachmentStepDto", attachment_id=17)
    scenario = TestCaseScenarioV2Dto.model_construct(steps=[SharedStepScenarioDtoStepsInner(attachment_step)])
    attachment = TestCaseAttachmentRowDto(
        entity="TestCaseAttachmentRowDto",
        id=17,
        name="evidence.txt",
        content_type="text/plain",
        content_length=8,
    )
    details = TestCaseDetails(test_case=tc, scenario=scenario, attachments=(attachment,))

    payload = _serialize_test_case_details(details, base_url="", project_id=7)
    plain = _format_test_case_details(details)

    assert payload["attachments"] == [
        {
            "attachment_id": 17,
            "attachment_kind": "test_case",
            "test_case_id": 1,
            "name": "evidence.txt",
            "content_type": "text/plain",
            "content_length": 8,
        }
    ]
    assert "evidence.txt (id: 17; content type: text/plain; content length: 8)" in plain


def test_serialize_test_case_details_keeps_listed_attachments_not_referenced_by_steps() -> None:
    tc = TestCaseDtoWithCF(id=1, name="Evidence", tags=[])
    attachment_step = AttachmentStepDto(type="AttachmentStepDto", attachment_id=17)
    scenario = TestCaseScenarioV2Dto.model_construct(steps=[SharedStepScenarioDtoStepsInner(attachment_step)])
    referenced = TestCaseAttachmentRowDto(entity="TestCaseAttachmentRowDto", id=17, name="step.log")
    unreferenced = TestCaseAttachmentRowDto(entity="TestCaseAttachmentRowDto", id=18, name="case.log")
    details = TestCaseDetails(test_case=tc, scenario=scenario, attachments=(referenced, unreferenced))

    payload = _serialize_test_case_details(details, base_url="", project_id=7)

    assert [attachment["attachment_id"] for attachment in payload["attachments"]] == [17, 18]


@pytest.mark.asyncio
async def test_list_test_cases_returns_paginated_results(service: SearchService, mock_client: AllureClient) -> None:
    page = PageTestCaseDto(
        content=[TestCaseDto(id=1, name="Login Flow")],
        total_elements=1,
        number=0,
        size=20,
        total_pages=1,
    )
    mock_client.list_test_cases.return_value = page

    result = await service.list_test_cases()

    assert result.total == 1
    assert result.page == 0
    assert result.total_pages == 1
    assert result.items[0].id == 1
    assert result.items[0].name == "Login Flow"
    mock_client.list_test_cases.assert_called_once_with(
        project_id=123,
        page=0,
        size=20,
        search=None,
        tags=None,
        status=None,
    )


@pytest.mark.asyncio
async def test_list_test_cases_passes_filters(service: SearchService, mock_client: AllureClient) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.list_test_cases.return_value = page

    await service.list_test_cases(
        page=1,
        size=50,
        name_filter="login",
        tags=["smoke", "auth"],
        status="Draft",
    )

    mock_client.list_test_cases.assert_called_once_with(
        project_id=123,
        page=1,
        size=50,
        search="login",
        tags=["smoke", "auth"],
        status="Draft",
    )


@pytest.mark.asyncio
async def test_search_test_cases_parses_query(service: SearchService, mock_client: AllureClient) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.list_test_cases.return_value = page

    await service.search_test_cases(
        query="login tag:SMOKE tag:auth",
        page=2,
        size=10,
    )

    mock_client.list_test_cases.assert_called_once_with(
        project_id=123,
        page=2,
        size=10,
        search="login",
        tags=["SMOKE", "auth"],
        status=None,
    )
    assert SearchService.search_test_cases.__doc__


@pytest.mark.asyncio
async def test_search_test_cases_normalizes_compact_aql(service: SearchService, mock_client: AllureClient) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.validate_test_case_query = AsyncMock(return_value=(True, 0))
    mock_client.search_test_cases_aql = AsyncMock(return_value=page)

    await service.search_test_cases(aql='status="Draft" and automated=true')

    mock_client.validate_test_case_query.assert_awaited_once_with(
        project_id=123,
        rql='status = "Draft" and automated = true',
    )
    mock_client.search_test_cases_aql.assert_awaited_once_with(
        project_id=123,
        rql='status = "Draft" and automated = true',
        page=0,
        size=20,
    )


@pytest.mark.asyncio
async def test_search_test_cases_normalizes_tag_shorthand_aql(
    service: SearchService, mock_client: AllureClient
) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.validate_test_case_query = AsyncMock(return_value=(True, 0))
    mock_client.search_test_cases_aql = AsyncMock(return_value=page)

    await service.search_test_cases(aql="tag:smoke tag:regression")

    mock_client.validate_test_case_query.assert_awaited_once_with(
        project_id=123,
        rql='tag = "smoke" and tag = "regression"',
    )


@pytest.mark.asyncio
async def test_search_test_cases_normalizes_grouped_tag_shorthand_aql(
    service: SearchService, mock_client: AllureClient
) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.validate_test_case_query = AsyncMock(return_value=(True, 0))
    mock_client.search_test_cases_aql = AsyncMock(return_value=page)

    await service.search_test_cases(aql="(tag:smoke tag:regression)")

    mock_client.validate_test_case_query.assert_awaited_once_with(
        project_id=123,
        rql='(tag = "smoke" and tag = "regression")',
    )


@pytest.mark.asyncio
async def test_search_test_cases_normalizes_mixed_tag_shorthand_aql(
    service: SearchService, mock_client: AllureClient
) -> None:
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client.validate_test_case_query = AsyncMock(return_value=(True, 0))
    mock_client.search_test_cases_aql = AsyncMock(return_value=page)

    await service.search_test_cases(aql='tag:smoke and status="Draft"')

    mock_client.validate_test_case_query.assert_awaited_once_with(
        project_id=123,
        rql='tag = "smoke" and status = "Draft"',
    )


def test_normalize_aql_preserves_quoted_operator_characters() -> None:
    assert normalize_aql('name ~= "a=b" and status="Draft"') == 'name ~= "a=b" and status = "Draft"'


def test_normalize_aql_closes_strings_after_even_backslashes() -> None:
    query = r'name ~= "C:\\Temp\\\\" and status="Draft"'

    assert normalize_aql(query) == r'name ~= "C:\\Temp\\\\" and status = "Draft"'


@pytest.mark.asyncio
async def test_list_test_cases_validates_project_id(service: SearchService) -> None:
    service._project_id = 0
    with pytest.raises(AllureValidationError, match="Project ID is required and must be positive"):
        await service.list_test_cases()


@pytest.mark.asyncio
async def test_list_test_cases_validates_pagination(service: SearchService) -> None:
    with pytest.raises(AllureValidationError, match="Page must be a non-negative integer"):
        await service.list_test_cases(page=-1)

    with pytest.raises(AllureValidationError, match="Size must be a positive integer"):
        await service.list_test_cases(size=0)

    with pytest.raises(AllureValidationError, match="Size must be 100 or less"):
        await service.list_test_cases(size=101)


def test_format_search_results_handles_empty() -> None:
    empty_page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client = MagicMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    empty_result = SearchService(client=mock_client)._build_result(empty_page)

    text = _format_search_results(empty_result, "login tag:auth", base_url="https://example.com", project_id=1)

    assert text == "No test cases found matching 'login tag:auth'."


def test_search_query_parser_parses_name_only() -> None:
    parsed = SearchQueryParser.parse("login flow")

    assert parsed.name_query == "login flow"
    assert parsed.tags == []


def test_search_query_parser_parses_single_tag() -> None:
    parsed = SearchQueryParser.parse("tag:smoke")

    assert parsed.name_query is None
    assert parsed.tags == ["smoke"]


def test_search_query_parser_parses_multiple_tags() -> None:
    parsed = SearchQueryParser.parse("tag:smoke tag:auth")

    assert parsed.name_query is None
    assert parsed.tags == ["smoke", "auth"]


def test_search_query_parser_parses_combined() -> None:
    parsed = SearchQueryParser.parse("login tag:auth")

    assert parsed.name_query == "login"
    assert parsed.tags == ["auth"]


def test_search_query_parser_normalizes_case() -> None:
    parsed = SearchQueryParser.parse("tag:SMOKE tag:Auth")

    assert parsed.tags == ["SMOKE", "Auth"]


def test_format_search_results_includes_tags_and_pagination() -> None:
    tag = TestTagDto.model_construct(name="smoke")
    items = [
        TestCaseDto(id=1, name="Login Flow", tags=[tag]),
        TestCaseDto(id=2, name="Logout", tags=[]),
    ]
    page = PageTestCaseDto(content=items, total_elements=2, number=0, size=1, total_pages=2)
    mock_client = MagicMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    result = SearchService(client=mock_client)._build_result(page)

    text = _format_search_results(result, "login", base_url="https://example.com", project_id=1)

    assert "Found 2 test cases matching 'login':" in text
    assert "[#1] Login Flow" in text
    assert "Test Case URL: https://example.com/project/1/test-cases/1" in text
    assert "tags: smoke" in text
    assert "[#2] Logout" in text
    assert "Test Case URL: https://example.com/project/1/test-cases/2" in text
    assert "tags: none" in text
    assert "Showing page 1 of 2" in text


def test_format_test_case_list_includes_url_for_project_zero() -> None:
    tc = TestCaseDto(id=1, name="Login")
    page = PageTestCaseDto(content=[tc], total_elements=1, total_pages=1, number=0, size=20)
    mock_client = MagicMock()
    mock_client.get_project.return_value = 0
    result = SearchService(client=mock_client)._build_result(page)

    text = _format_test_case_list(result, base_url="https://example.com", project_id=0)

    assert "Test Case URL: https://example.com/project/0/test-cases/1" in text


# =============================================
# AQL Search Tests
# =============================================


@pytest.fixture
def mock_client_with_aql() -> AllureClient:
    """Client mock with AQL-specific methods."""
    client = MagicMock(spec=AllureClient)
    client.list_test_cases = AsyncMock()
    client.get_test_case = AsyncMock()
    client.get_test_case_scenario = AsyncMock()
    client.search_test_cases_aql = AsyncMock()
    client.validate_test_case_query = AsyncMock()
    client.get_project.return_value = 123
    return client


@pytest.fixture
def aql_service(mock_client_with_aql: AllureClient) -> SearchService:
    return SearchService(client=mock_client_with_aql)


@pytest.mark.asyncio
async def test_search_test_cases_aql_bypasses_parser(
    aql_service: SearchService, mock_client_with_aql: AllureClient
) -> None:
    """When AQL is provided, SearchService should bypass query parser and call AQL client method."""
    page = PageTestCaseDto(
        content=[TestCaseDto(id=1, name="Failed Test")],
        total_elements=1,
        number=0,
        size=20,
        total_pages=1,
    )
    mock_client_with_aql.validate_test_case_query.return_value = (True, 1)
    mock_client_with_aql.search_test_cases_aql.return_value = page

    result = await aql_service.search_test_cases(
        aql='status="failed" and tag="regression"',
        page=0,
        size=20,
    )

    assert result.total == 1
    assert result.items[0].name == "Failed Test"
    mock_client_with_aql.validate_test_case_query.assert_awaited_once_with(
        project_id=123,
        rql='status = "failed" and tag = "regression"',
    )
    mock_client_with_aql.search_test_cases_aql.assert_awaited_once_with(
        project_id=123,
        rql='status = "failed" and tag = "regression"',
        page=0,
        size=20,
    )
    # Should NOT call list_test_cases when using AQL
    mock_client_with_aql.list_test_cases.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_test_cases_aql_validates_before_search(
    aql_service: SearchService, mock_client_with_aql: AllureClient
) -> None:
    """AQL search should validate syntax before executing query."""
    mock_client_with_aql.validate_test_case_query.return_value = (False, None)

    with pytest.raises(AllureValidationError, match="Invalid AQL syntax"):
        await aql_service.search_test_cases(
            aql="invalid syntax here",
            page=0,
            size=20,
        )

    mock_client_with_aql.validate_test_case_query.assert_awaited_once()
    # Should NOT proceed to search after validation failure
    mock_client_with_aql.search_test_cases_aql.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_test_cases_aql_empty_string_raises(aql_service: SearchService) -> None:
    """Empty AQL query should raise validation error."""
    with pytest.raises(AllureValidationError, match="AQL query must be a non-empty string"):
        await aql_service.search_test_cases(aql="   ", page=0, size=20)


@pytest.mark.asyncio
async def test_search_test_cases_simple_query_still_works(
    aql_service: SearchService, mock_client_with_aql: AllureClient
) -> None:
    """Simple query mode should work as before when AQL is not provided."""
    page = PageTestCaseDto(content=[], total_elements=0, number=0, size=20, total_pages=0)
    mock_client_with_aql.list_test_cases.return_value = page

    await aql_service.search_test_cases(query="login tag:smoke", page=0, size=20)

    # Should use simple query path, not AQL
    mock_client_with_aql.list_test_cases.assert_called_once_with(
        project_id=123,
        page=0,
        size=20,
        search="login",
        tags=["smoke"],
        status=None,
    )
    mock_client_with_aql.search_test_cases_aql.assert_not_awaited()
    mock_client_with_aql.validate_test_case_query.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_test_cases_requires_query_or_aql(aql_service: SearchService) -> None:
    """Must provide either query or aql parameter."""
    with pytest.raises(AllureValidationError, match="Search query must be a non-empty string"):
        await aql_service.search_test_cases(page=0, size=20)


@pytest.mark.asyncio
async def test_search_test_cases_aql_respects_pagination(
    aql_service: SearchService, mock_client_with_aql: AllureClient
) -> None:
    """AQL search should respect pagination parameters."""
    page = PageTestCaseDto(
        content=[TestCaseDto(id=1, name="Test")],
        total_elements=50,
        number=2,
        size=10,
        total_pages=5,
    )
    mock_client_with_aql.validate_test_case_query.return_value = (True, 50)
    mock_client_with_aql.search_test_cases_aql.return_value = page

    result = await aql_service.search_test_cases(
        aql='tag in ["smoke", "e2e"]',
        page=2,
        size=10,
    )

    assert result.page == 2
    assert result.size == 10
    assert result.total_pages == 5
    mock_client_with_aql.search_test_cases_aql.assert_awaited_once_with(
        project_id=123,
        rql='tag in ["smoke", "e2e"]',
        page=2,
        size=10,
    )


def test_format_search_results_with_aql_query() -> None:
    """Search results formatter should work with AQL query strings."""
    items = [
        TestCaseDto(id=1, name="Failed Test", tags=[TestTagDto.model_construct(name="regression")]),
    ]
    page = PageTestCaseDto(content=items, total_elements=1, number=0, size=20, total_pages=1)
    mock_client = MagicMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    result = SearchService(client=mock_client)._build_result(page)

    text = _format_search_results(
        result,
        'status="failed" and tag="regression"',
        base_url="https://example.com",
        project_id=1,
    )

    assert 'Found 1 test cases matching \'status="failed" and tag="regression"\'' in text
    assert "[#1] Failed Test" in text
    assert "Test Case URL: https://example.com/project/1/test-cases/1" in text
    assert "tags: regression" in text


@pytest.mark.asyncio
async def test_get_test_case_details_falls_back_to_the_steps_of_the_last_result(
    service: SearchService, mock_client: AllureClient
) -> None:
    """A test case created from autotest results has no scenario; TestOps shows its latest result's steps."""
    mock_client.get_test_case = AsyncMock(return_value=TestCaseDto(id=123, name="Imported"))
    mock_client.get_test_case_scenario = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    last_result = TestCaseScenarioV2Dto(steps=[_body_step("Navigate")])
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=last_result)

    details = await service.get_test_case_details(123)

    assert details.scenario is last_result
    assert details.steps_source == "last_result"
    mock_client.get_test_case_scenario_from_last_result.assert_awaited_once_with(123)
    payload = _serialize_test_case_details(details, base_url="https://example.com", project_id=1)
    assert payload["steps"] == [{"index": 1, "action": "Navigate"}]
    assert payload["steps_source"] == "last_result"
    assert "**Steps (from the latest test result):**" in _format_test_case_details(details)


@pytest.mark.asyncio
async def test_get_test_case_details_keeps_the_authored_scenario(
    service: SearchService, mock_client: AllureClient
) -> None:
    authored = TestCaseScenarioV2Dto(steps=[_body_step("Authored")])
    mock_client.get_test_case = AsyncMock(return_value=TestCaseDto(id=123, name="Manual"))
    mock_client.get_test_case_scenario = AsyncMock(return_value=authored)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock()

    details = await service.get_test_case_details(123)

    assert details.scenario is authored
    assert details.steps_source == "scenario"
    mock_client.get_test_case_scenario_from_last_result.assert_not_awaited()
    payload = _serialize_test_case_details(details, base_url="https://example.com", project_id=1)
    assert payload["steps_source"] == "scenario"
    assert "**Steps:**" in _format_test_case_details(details)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    [
        AllureNotFoundError("no run"),
        AllureAPIError("boom"),
        TestCaseScenarioV2Dto(steps=[]),
    ],
)
async def test_get_test_case_details_without_a_last_result_has_no_steps(
    service: SearchService, mock_client: AllureClient, outcome: object
) -> None:
    empty = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=TestCaseDto(id=123, name="Empty"))
    mock_client.get_test_case_scenario = AsyncMock(return_value=empty)
    if isinstance(outcome, BaseException):
        mock_client.get_test_case_scenario_from_last_result = AsyncMock(side_effect=outcome)
    else:
        mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=outcome)

    details = await service.get_test_case_details(123)

    assert details.scenario is empty
    assert details.steps_source == "scenario"
