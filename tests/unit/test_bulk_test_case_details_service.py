"""Service-level tests for bulk test case details (GH-514 / 13-1)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.client import AllureClient, AllureValidationError, PageTestCaseDto, TestCaseDto
from src.client.exceptions import AllureAPIError, TestCaseNotFoundError
from src.services.search_service import (
    DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS,
    MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE,
    MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY,
    SearchService,
)


@pytest.fixture
def mock_client() -> AllureClient:
    client = MagicMock(spec=AllureClient)
    client.list_test_cases = AsyncMock()
    client.search_test_cases_aql = AsyncMock()
    client.validate_test_case_query = AsyncMock(return_value=(True, 1))
    client.get_test_case = AsyncMock()
    client.get_test_case_scenario = AsyncMock()
    client.get_test_case_scenario_from_last_result = AsyncMock()
    client.list_test_case_attachments = AsyncMock()
    client.get_project.return_value = 123
    return client


@pytest.fixture
def service(mock_client: AllureClient) -> SearchService:
    return SearchService(client=mock_client)


def _make_details(tc_id: int, name: str = "TC"):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto

    tc = TestCaseDtoWithCF(id=tc_id, name=name, tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    return tc, scenario


# ---- exactly-one selector validation ----


@pytest.mark.asyncio
async def test_bulk_exactly_one_selector_neither_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="Exactly one selector"):
        await service.get_bulk_test_case_details()


@pytest.mark.asyncio
async def test_bulk_exactly_one_selector_both_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="Exactly one selector"):
        await service.get_bulk_test_case_details(test_case_ids=[1], aql='tag="smoke"')


@pytest.mark.asyncio
async def test_bulk_exactly_one_selector_both_query_and_ids_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="Exactly one selector"):
        await service.get_bulk_test_case_details(test_case_ids=[1], query="login")


# ---- cap / empty / bad IDs ----


@pytest.mark.asyncio
async def test_bulk_empty_list_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="non-empty list"):
        await service.get_bulk_test_case_details(test_case_ids=[])


@pytest.mark.asyncio
async def test_bulk_bad_ids_negative_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="Invalid test case ID"):
        await service.get_bulk_test_case_details(test_case_ids=[-1])


@pytest.mark.asyncio
async def test_bulk_bad_ids_non_int_raises(service: SearchService):
    with pytest.raises(AllureValidationError, match="Invalid test case ID"):
        await service.get_bulk_test_case_details(test_case_ids=[1, "bad"])  # type: ignore[list-item]


@pytest.mark.asyncio
async def test_bulk_cap_violation_ids(service: SearchService, mock_client: AllureClient):
    ids = list(range(1, MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE + 2))
    with pytest.raises(AllureValidationError, match="at most"):
        await service.get_bulk_test_case_details(test_case_ids=ids)
    mock_client.get_test_case.assert_not_awaited()


@pytest.mark.asyncio
async def test_bulk_cap_enforced_before_upstream_aql(service: SearchService, mock_client: AllureClient):
    # size max 100 prevents exceeding cap, but test the path where resolved page > cap
    # Simulate a page that returns 101 items via mocking search_test_cases result
    # We patch search_test_cases to return >100
    from src.services.search_service import TestCaseListResult

    mock_client.get_project.return_value = 123

    async def fake_search(*args, **kwargs):
        return TestCaseListResult(
            items=[TestCaseDto(id=i, name=f"TC{i}") for i in range(1, 102)],
            total=101,
            page=0,
            size=100,
            total_pages=1,
        )

    service.search_test_cases = AsyncMock(side_effect=fake_search)  # type: ignore[method-assign]

    with pytest.raises(AllureValidationError, match="at most"):
        await service.get_bulk_test_case_details(aql='tag="smoke"', page=0, size=100)


# ---- deduplication ----


@pytest.mark.asyncio
async def test_bulk_deduplicates_ids(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=tc)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1, 1, 1, 1])

    assert result.total == 1
    assert result.succeeded == 1
    mock_client.get_test_case.assert_awaited_once_with(1)


# ---- not-found vs transient per-item errors ----


@pytest.mark.asyncio
async def test_bulk_per_item_not_found_and_success(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])

    # First ID succeeds, second fails not found, third fails transient
    async def get_tc_side_effect(tc_id):
        if tc_id == 1:
            return tc
        if tc_id == 2:
            raise TestCaseNotFoundError(test_case_id=2)
        raise AllureAPIError("transient 500")

    mock_client.get_test_case = AsyncMock(side_effect=get_tc_side_effect)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1, 2, 3])

    assert result.total == 3
    assert result.succeeded == 1
    assert result.failed == 2
    assert len(result.items) == 1
    assert len(result.errors) == 2
    codes = {e.code for e in result.errors}
    assert "not_found" in codes
    assert "unavailable" in codes
    # IDs preserved in errors
    assert {e.test_case_id for e in result.errors} == {2, 3}


@pytest.mark.asyncio
async def test_bulk_transient_error_code_unavailable(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])

    mock_client.get_test_case = AsyncMock(side_effect=AllureAPIError("timeout"))
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1])

    assert result.failed == 1
    assert result.errors[0].code == "unavailable"


# ---- fields projection ----


@pytest.mark.asyncio
async def test_bulk_default_fields_minimal_diff_set(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=tc)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1])

    # Service defaults to minimal diff set + id
    assert set(result.fields) == set(["id", *DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS])


@pytest.mark.asyncio
async def test_bulk_unknown_field_rejected(service: SearchService):
    with pytest.raises(AllureValidationError, match="Unknown field"):
        await service.get_bulk_test_case_details(test_case_ids=[1], fields=["nonexistent"])


@pytest.mark.asyncio
async def test_bulk_explicit_fields_validated_and_id_always_included(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=tc)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1], fields=["name"])
    assert "name" in result.fields
    assert "id" in result.fields
    assert "tags" not in result.fields


# ---- depth applies only to steps ----


@pytest.mark.asyncio
async def test_bulk_depth_ignored_when_steps_not_requested(service: SearchService, mock_client: AllureClient):
    # depth should still be stored but tool layer will ignore it
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=tc)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    result = await service.get_bulk_test_case_details(test_case_ids=[1], fields=["name"], depth=5)
    assert result.depth == 5
    assert result.fields == ["id", "name"]


# ---- dedicated constants ----


def test_bulk_dedicated_constants_values():
    assert MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE == 100
    assert 5 <= MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY <= 10


# ---- AQL selector ----


@pytest.mark.asyncio
async def test_bulk_aql_selector_resolves_ids_and_fetches_details(service: SearchService, mock_client: AllureClient):
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto
    from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto

    tc = TestCaseDtoWithCF(id=1, name="One", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])
    mock_client.get_test_case = AsyncMock(return_value=tc)
    mock_client.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))

    # mock search via client calls
    mock_client.validate_test_case_query = AsyncMock(return_value=(True, 1))
    mock_client.search_test_cases_aql = AsyncMock(
        return_value=PageTestCaseDto(
            content=[TestCaseDto(id=1, name="One")], total_elements=1, number=0, size=20, total_pages=1
        )
    )

    result = await service.get_bulk_test_case_details(aql='tag="smoke"', page=0, size=20)

    assert result.total == 1
    assert result.succeeded == 1
    assert result.query == 'tag="smoke"'
    assert result.page == 0


@pytest.mark.asyncio
async def test_bulk_aql_invalid_syntax_mirrors_search(service: SearchService, mock_client: AllureClient):
    mock_client.validate_test_case_query = AsyncMock(return_value=(False, None))
    with pytest.raises(AllureValidationError, match="Invalid AQL syntax"):
        await service.get_bulk_test_case_details(aql="invalid syntax", page=0, size=20)
    mock_client.search_test_cases_aql.assert_not_awaited()


# ---- bounded semaphore usage (concurrency constant) ----


@pytest.mark.asyncio
async def test_bulk_concurrency_uses_dedicated_constant(service: SearchService, mock_client: AllureClient):
    # Verify semaphore limit is the dedicated constant by checking concurrent fetches don't exceed it
    # Use a counter to track max concurrent fetches

    concurrent = 0
    max_seen = 0

    async def fake_get_details(tc_id):
        nonlocal concurrent, max_seen
        concurrent += 1
        max_seen = max(max_seen, concurrent)
        await asyncio.sleep(0.01)
        concurrent -= 1
        return MagicMock()

    # need to patch get_test_case_details to track concurrency
    service.get_test_case_details = AsyncMock(side_effect=fake_get_details)  # type: ignore[method-assign]

    ids = list(range(1, 10))
    result = await service.get_bulk_test_case_details(test_case_ids=ids)
    assert result.total == 9
    assert max_seen <= MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY
    assert max_seen > 0
