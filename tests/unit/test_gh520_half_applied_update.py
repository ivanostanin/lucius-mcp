"""Regression tests for GH-520: issue links must not be half-applied when validation fails."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.client import TestCaseDtoWithCF
from src.client.exceptions import AllureValidationError
from src.client.generated.models import IssueDto
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from src.services.test_layer_service import TestLayerService


@pytest.fixture
def mock_client() -> AsyncMock:
    c = AsyncMock(spec=__import__("src.client", fromlist=["AllureClient"]).AllureClient)
    c.api_client = MagicMock()
    c.get_project.return_value = 1
    return c


@pytest.fixture
def service(mock_client) -> TestCaseService:
    return TestCaseService(client=mock_client, test_layer_service=AsyncMock(spec=TestLayerService))


def _make_case(case_id=1, issues=None):
    return TestCaseDtoWithCF(id=case_id, project_id=1, name="Case", issues=issues)


@pytest.mark.asyncio
@patch("src.services.integration_service.IntegrationService")
async def test_update_with_invalid_custom_field_and_issue_add_does_not_write_issues(mock_int_svc, service, mock_client):
    mock_int_svc.return_value.resolve_integration_for_issues = AsyncMock(return_value=1)
    mock_client.get_test_case.return_value = _make_case(42, issues=[])
    mock_client.get_test_case_custom_fields.return_value = []
    service._cf_cache[1] = {
        "Component": {
            "id": 10,
            "project_cf_id": 999,
            "required": False,
            "single_select": False,
            "values": ["Backend"],
            "values_map": {"Backend": 1},
        }
    }
    data = TestCaseUpdate(issues=["PROJ-1"], custom_fields={"Bogus": "x"})
    with pytest.raises(AllureValidationError, match="Fields not found: Bogus"):
        await service.update_test_case(42, data)
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_with_invalid_custom_field_and_clear_issues_does_not_clear(service, mock_client):
    mock_client.get_test_case.return_value = _make_case(43, issues=[IssueDto(id=100, name="PROJ-2", integration_id=1)])
    mock_client.get_test_case_custom_fields.return_value = []
    service._cf_cache[1] = {
        "Component": {
            "id": 10,
            "project_cf_id": 999,
            "required": False,
            "single_select": False,
            "values": ["Backend"],
            "values_map": {"Backend": 1},
        }
    }
    data = TestCaseUpdate(clear_issues=True, custom_fields={"Bogus": "x"})
    with pytest.raises(AllureValidationError, match="Fields not found: Bogus"):
        await service.update_test_case(43, data)
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_with_invalid_custom_field_and_remove_issues_does_not_remove(service, mock_client):
    mock_client.get_test_case.return_value = _make_case(44, issues=[IssueDto(id=101, name="PROJ-2", integration_id=1)])
    mock_client.get_test_case_custom_fields.return_value = []
    service._cf_cache[1] = {
        "Component": {
            "id": 10,
            "project_cf_id": 999,
            "required": False,
            "single_select": False,
            "values": ["Backend"],
            "values_map": {"Backend": 1},
        }
    }
    data = TestCaseUpdate(remove_issues=["PROJ-2"], custom_fields={"Bogus": "x"})
    with pytest.raises(AllureValidationError, match="Fields not found: Bogus"):
        await service.update_test_case(44, data)
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_with_invalid_test_layer_and_issues_does_not_write_issues(service, mock_client):
    from src.client.exceptions import AllureNotFoundError

    mock_client.get_test_case.return_value = _make_case(45, issues=[])
    service._test_layer_service.get_test_layer = AsyncMock(side_effect=AllureNotFoundError("not found"))
    service._test_layer_service.list_test_layers = AsyncMock(return_value=[])
    data = TestCaseUpdate(issues=["PROJ-1"], test_layer_id=9999)
    with pytest.raises(AllureValidationError):
        await service.update_test_case(45, data)
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_with_all_valid_inputs_still_links_issues(service, mock_client):
    fresh = _make_case(46, issues=[])
    refreshed = TestCaseDtoWithCF(id=46, project_id=1, name="Case", issues=[IssueDto(id=1, name="PROJ-1")])
    call_count = 0

    async def _get_case(cid):
        nonlocal call_count
        call_count += 1
        return fresh if call_count == 1 else refreshed

    service.get_test_case = AsyncMock(side_effect=_get_case)
    service.get_test_case_custom_fields_values = AsyncMock(return_value={})
    mock_client.get_test_case_custom_fields = AsyncMock(return_value=[])
    mock_client.update_test_case = AsyncMock(return_value=None)
    service._cf_cache[1] = {
        "Component": {
            "id": 10,
            "project_cf_id": 999,
            "required": False,
            "single_select": False,
            "values": ["Backend"],
            "values_map": {"Backend": 1},
        }
    }
    with patch("src.services.integration_service.IntegrationService") as m:
        m.return_value.resolve_integration_for_issues = AsyncMock(return_value=1)
        with patch("src.client.generated.api.test_case_bulk_controller_api.TestCaseBulkControllerApi") as b:
            b.return_value.issue_add1 = AsyncMock()
            data = TestCaseUpdate(issues=["PROJ-1"], custom_fields={"Component": "Backend"})
            result = await service.update_test_case(46, data)
            b.return_value.issue_add1.assert_called_once()
            mock_client.update_test_case.assert_called()
            assert result is not None
