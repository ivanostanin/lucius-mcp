"""Unit tests for GH-511: create_test_case payload mapping for precondition, expected_result and links."""

from unittest.mock import AsyncMock, Mock

import pytest

from src.client.generated.models.test_case_create_v2_dto import TestCaseCreateV2Dto
from src.services.test_case_service import TestCaseService


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.get_project = Mock(return_value=42)
    return client


@pytest.fixture
def service(mock_client: AsyncMock) -> TestCaseService:
    return TestCaseService(client=mock_client)


@pytest.mark.asyncio
async def test_create_with_precondition_and_expected_result(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Payload includes precondition and expected_result."""
    created = Mock(id=1, name="TC")
    mock_client.create_test_case = AsyncMock(return_value=created)
    service._validate_project_id = Mock()  # type: ignore[method-assign]
    service._validate_name = Mock()  # type: ignore[method-assign]
    service._validate_steps = Mock()  # type: ignore[method-assign]
    service._validate_tags = Mock()  # type: ignore[method-assign]
    service._validate_attachments = Mock()  # type: ignore[method-assign]
    service._validate_custom_fields = Mock()  # type: ignore[method-assign]
    service._validate_test_layer = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_steps = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_global_attachments = AsyncMock(return_value=None)  # type: ignore[method-assign]

    await service.create_test_case(
        name="TC",
        precondition="Given logged in",
        expected_result="Dashboard visible",
    )

    mock_client.create_test_case.assert_called_once()
    dto: TestCaseCreateV2Dto = mock_client.create_test_case.call_args[0][0]
    assert dto.precondition == "Given logged in"
    assert dto.expected_result == "Dashboard visible"


@pytest.mark.asyncio
async def test_create_with_links_normalized(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Links dicts are normalized via normalize_links and converted to ExternalLinkDto."""
    created = Mock(id=2, name="TC2")
    mock_client.create_test_case = AsyncMock(return_value=created)
    service._validate_project_id = Mock()  # type: ignore[method-assign]
    service._validate_name = Mock()  # type: ignore[method-assign]
    service._validate_steps = Mock()  # type: ignore[method-assign]
    service._validate_tags = Mock()  # type: ignore[method-assign]
    service._validate_attachments = Mock()  # type: ignore[method-assign]
    service._validate_custom_fields = Mock()  # type: ignore[method-assign]
    service._validate_test_layer = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_steps = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_global_attachments = AsyncMock(return_value=None)  # type: ignore[method-assign]

    links = [
        {"name": "Jira", "url": "https://example.com/browse/PROJ-1", "type": "issue"},
        {"name": "Spec", "url": "https://example.com/spec"},
    ]

    await service.create_test_case(name="TC2", links=links)

    mock_client.create_test_case.assert_called_once()
    dto: TestCaseCreateV2Dto = mock_client.create_test_case.call_args[0][0]
    assert dto.links is not None
    assert len(dto.links) == 2
    assert dto.links[0].name == "Jira"
    assert dto.links[0].url == "https://example.com/browse/PROJ-1"
    assert dto.links[0].type == "issue"
    assert dto.links[1].name == "Spec"
    assert dto.links[1].url == "https://example.com/spec"
    assert dto.links[1].type is None


@pytest.mark.asyncio
async def test_create_with_only_precondition(service: TestCaseService, mock_client: AsyncMock) -> None:
    """Only precondition set — expected_result and links stay None."""
    created = Mock(id=3, name="TC3")
    mock_client.create_test_case = AsyncMock(return_value=created)
    service._validate_project_id = Mock()  # type: ignore[method-assign]
    service._validate_name = Mock()  # type: ignore[method-assign]
    service._validate_steps = Mock()  # type: ignore[method-assign]
    service._validate_tags = Mock()  # type: ignore[method-assign]
    service._validate_attachments = Mock()  # type: ignore[method-assign]
    service._validate_custom_fields = Mock()  # type: ignore[method-assign]
    service._validate_test_layer = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_steps = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_global_attachments = AsyncMock(return_value=None)  # type: ignore[method-assign]

    await service.create_test_case(name="TC3", precondition="pre only")

    mock_client.create_test_case.assert_called_once()
    dto: TestCaseCreateV2Dto = mock_client.create_test_case.call_args[0][0]
    assert dto.precondition == "pre only"
    assert dto.expected_result is None
    assert dto.links is None


@pytest.mark.asyncio
async def test_create_with_all_three_fields(service: TestCaseService, mock_client: AsyncMock) -> None:
    """All three new fields forwarded together."""
    created = Mock(id=4, name="TC4")
    mock_client.create_test_case = AsyncMock(return_value=created)
    service._validate_project_id = Mock()  # type: ignore[method-assign]
    service._validate_name = Mock()  # type: ignore[method-assign]
    service._validate_steps = Mock()  # type: ignore[method-assign]
    service._validate_tags = Mock()  # type: ignore[method-assign]
    service._validate_attachments = Mock()  # type: ignore[method-assign]
    service._validate_custom_fields = Mock()  # type: ignore[method-assign]
    service._validate_test_layer = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_steps = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_global_attachments = AsyncMock(return_value=None)  # type: ignore[method-assign]

    await service.create_test_case(
        name="TC4",
        precondition="pre",
        expected_result="exp",
        links=[{"name": "Docs", "url": "https://example.com/docs"}],
    )

    mock_client.create_test_case.assert_called_once()
    dto: TestCaseCreateV2Dto = mock_client.create_test_case.call_args[0][0]
    assert dto.precondition == "pre"
    assert dto.expected_result == "exp"
    assert dto.links is not None and len(dto.links) == 1
    assert dto.links[0].name == "Docs"


@pytest.mark.asyncio
async def test_create_with_none_preserves_absent(service: TestCaseService, mock_client: AsyncMock) -> None:
    """No new fields -> DTO has None for all three (backward compat)."""
    created = Mock(id=5, name="TC5")
    mock_client.create_test_case = AsyncMock(return_value=created)
    service._validate_project_id = Mock()  # type: ignore[method-assign]
    service._validate_name = Mock()  # type: ignore[method-assign]
    service._validate_steps = Mock()  # type: ignore[method-assign]
    service._validate_tags = Mock()  # type: ignore[method-assign]
    service._validate_attachments = Mock()  # type: ignore[method-assign]
    service._validate_custom_fields = Mock()  # type: ignore[method-assign]
    service._validate_test_layer = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_steps = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._add_global_attachments = AsyncMock(return_value=None)  # type: ignore[method-assign]

    await service.create_test_case(name="TC5")

    mock_client.create_test_case.assert_called_once()
    dto: TestCaseCreateV2Dto = mock_client.create_test_case.call_args[0][0]
    assert dto.precondition is None
    assert dto.expected_result is None
    assert dto.links is None
