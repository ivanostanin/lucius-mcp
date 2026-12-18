"""Tool-level tests for bulk read (plain/JSON parity, URL, per-item errors, projection)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.client import AllureClient, TestCaseDto, TestCaseDtoWithCF, TestCaseScenarioV2Dto
from src.client.exceptions import TestCaseNotFoundError
from src.client.generated.models.page_test_case_attachment_row_dto import PageTestCaseAttachmentRowDto
from src.services.search_service import DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS
from src.tools.search import get_bulk_test_case_details


@pytest.fixture
def mock_client_ctx():
    client = MagicMock(spec=AllureClient)
    client.get_project.return_value = 1
    client.get_base_url.return_value = "https://example.com"
    tc = TestCaseDtoWithCF(id=1, name="Alpha", description="Desc", precondition="Pre", tags=[])
    tc.custom_fields = []
    scenario = TestCaseScenarioV2Dto(steps=[])
    client.get_test_case = AsyncMock(return_value=tc)
    client.get_test_case_scenario = AsyncMock(return_value=scenario)
    client.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    client.list_test_case_attachments = AsyncMock(return_value=PageTestCaseAttachmentRowDto(content=[], last=True))
    client.list_test_cases = AsyncMock()
    client.validate_test_case_query = AsyncMock(return_value=(True, 1))
    client.search_test_cases_aql = AsyncMock()
    return client


@pytest.mark.asyncio
async def test_bulk_tool_json_and_plain_parity_by_ids(mock_client_ctx):
    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        # JSON
        out_json = await get_bulk_test_case_details(test_case_ids=[1], output_format="json")
        # Plain
        out_plain = await get_bulk_test_case_details(test_case_ids=[1], output_format="plain")

    assert out_json.structured_content
    payload = out_json.structured_content
    assert payload["total"] == 1
    assert payload["succeeded"] == 1
    assert "url" not in payload["items"][
        0
    ] or "https://example.com" in str(  # lgtm[py/incomplete-url-substring-sanitization]
        payload["items"][0].get("url", "")
    )
    # Minimal default fields should be present, full fields not
    item = payload["items"][0]
    # id always included
    assert "id" in item
    # default minimal set fields should be in item
    for f in DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS:
        assert f in item, f"missing default field {f}"

    assert str(out_plain)
    assert "Bulk fetched" in str(out_plain)


@pytest.mark.asyncio
async def test_bulk_tool_explicit_projection_omits_unrequested_keys(mock_client_ctx):
    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        out = await get_bulk_test_case_details(test_case_ids=[1], fields=["name", "tags"], output_format="json")

    item = out.structured_content["items"][0]
    assert set(item.keys()) == {"id", "name", "tags"} or set(item.keys()) == {
        "id",
        "name",
        "tags",
        "url",
    }  # url tied to id
    # Ensure precondition not present
    assert "precondition" not in item
    assert "expected_result" not in item


@pytest.mark.asyncio
async def test_bulk_tool_url_enrichment(mock_client_ctx):
    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        out = await get_bulk_test_case_details(test_case_ids=[1], fields=["name", "url"], output_format="json")

    item = out.structured_content["items"][0]
    assert item["url"] == "https://example.com/project/1/test-cases/1"


@pytest.mark.asyncio
async def test_bulk_tool_per_item_errors_do_not_fail_batch(mock_client_ctx):
    # First succeeds, second not found
    from src.client import TestCaseDtoWithCF, TestCaseScenarioV2Dto

    tc = TestCaseDtoWithCF(id=1, name="Alpha", tags=[])
    scenario = TestCaseScenarioV2Dto(steps=[])

    async def get_tc_side_effect(tc_id):
        if tc_id == 1:
            return tc
        raise TestCaseNotFoundError(test_case_id=2)

    mock_client_ctx.get_test_case = AsyncMock(side_effect=get_tc_side_effect)
    mock_client_ctx.get_test_case_scenario = AsyncMock(return_value=scenario)
    mock_client_ctx.get_test_case_scenario_from_last_result = AsyncMock(return_value=TestCaseScenarioV2Dto(steps=[]))
    mock_client_ctx.list_test_case_attachments = AsyncMock(
        return_value=PageTestCaseAttachmentRowDto(content=[], last=True)
    )

    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        out = await get_bulk_test_case_details(test_case_ids=[1, 2], output_format="json")
        out_plain = await get_bulk_test_case_details(test_case_ids=[1, 2], output_format="plain")

    assert out.structured_content["succeeded"] == 1
    assert out.structured_content["failed"] == 1
    assert out.structured_content["errors"][0]["code"] == "not_found"
    assert "Bulk fetched" in str(out_plain)
    assert "not_found" in str(out_plain) or "ID 2" in str(out_plain)


@pytest.mark.asyncio
async def test_bulk_tool_cap_enforced_before_upstream(mock_client_ctx):
    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        ids = list(range(1, 102))
        with pytest.raises(Exception, match="at most 100"):
            await get_bulk_test_case_details(test_case_ids=ids, output_format="json")

    mock_client_ctx.get_test_case.assert_not_awaited()


@pytest.mark.asyncio
async def test_bulk_tool_aql_selector_plain_json_parity(mock_client_ctx):
    # Setup AQL to resolve 1 case
    mock_client_ctx.validate_test_case_query = AsyncMock(return_value=(True, 1))
    mock_client_ctx.search_test_cases_aql = AsyncMock(
        return_value=__import__("src.client").client.PageTestCaseDto(
            content=[TestCaseDto(id=1, name="One")], total_elements=1, number=0, size=20, total_pages=1
        )
    )

    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        out_json = await get_bulk_test_case_details(aql='tag="smoke"', page=0, size=20, output_format="json")
        out_plain = await get_bulk_test_case_details(aql='tag="smoke"', page=0, size=20, output_format="plain")

    assert out_json.structured_content["query"] == 'tag="smoke"'
    assert str(out_plain) and "Selector query" in str(out_plain)


@pytest.mark.asyncio
async def test_bulk_tool_depth_applies_only_when_steps_requested(mock_client_ctx):
    with patch("src.tools.search.AllureClient.from_env") as mock_from_env:
        mock_from_env.return_value.__aenter__ = AsyncMock(return_value=mock_client_ctx)
        mock_from_env.return_value.__aexit__ = AsyncMock(return_value=False)

        out = await get_bulk_test_case_details(test_case_ids=[1], fields=["name"], depth=5, output_format="json")

    # steps not in fields -> steps should not be in item
    assert "steps" not in out.structured_content["items"][0]
