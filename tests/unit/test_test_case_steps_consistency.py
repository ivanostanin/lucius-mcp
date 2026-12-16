"""Regression tests for step validation and nested step creation in test case tools.

Issue #525: create_test_case and update_test_case handled step input differently.
Update skipped ``_validate_steps`` and create silently dropped nested steps and
steps without an ``action``.
"""

from unittest.mock import AsyncMock, Mock

import pytest

from src.client import AllureClient
from src.client.exceptions import AllureValidationError
from src.client.generated.models import (
    ScenarioStepCreatedResponseDto,
    TestCaseDto,
    TestCaseScenarioV2Dto,
)
from src.services.attachment_service import AttachmentService
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from src.services.test_layer_service import TestLayerService


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock(spec=AllureClient)
    client.api_client = Mock()
    client.get_project.return_value = 1
    return client


@pytest.fixture
def service(mock_client: AsyncMock) -> TestCaseService:
    return TestCaseService(
        client=mock_client,
        attachment_service=AsyncMock(spec=AttachmentService),
        test_layer_service=AsyncMock(spec=TestLayerService),
    )


@pytest.fixture
def update_mocks(mock_client: AsyncMock) -> None:
    mock_client.get_test_case.return_value = TestCaseDto(id=1, name="Case", project_id=1)
    mock_client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[])
    mock_client.update_test_case.return_value = TestCaseDto(id=1, name="Case", project_id=1)
    mock_client.create_scenario_step.return_value = ScenarioStepCreatedResponseDto(created_step_id=500, scenario=None)


@pytest.mark.asyncio
async def test_update_rejects_non_string_step_action(
    service: TestCaseService, mock_client: AsyncMock, update_mocks: None
) -> None:
    with pytest.raises(AllureValidationError, match="'action' must be a string"):
        await service.update_test_case(1, TestCaseUpdate(steps=[{"action": 123}]))
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_rejects_step_without_action(
    service: TestCaseService, mock_client: AsyncMock, update_mocks: None
) -> None:
    with pytest.raises(AllureValidationError, match="'action' is required"):
        await service.update_test_case(1, TestCaseUpdate(steps=[{"expected": "only expected"}]))
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_rejects_empty_action(
    service: TestCaseService, mock_client: AsyncMock, update_mocks: None
) -> None:
    with pytest.raises(AllureValidationError, match="'action' is required"):
        await service.update_test_case(1, TestCaseUpdate(steps=[{"action": "   "}]))
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_rejects_non_string_nested_action(
    service: TestCaseService, mock_client: AsyncMock, update_mocks: None
) -> None:
    steps = [{"action": "Parent", "steps": [{"action": 123}]}]
    with pytest.raises(AllureValidationError, match="'action' must be a string"):
        await service.update_test_case(1, TestCaseUpdate(steps=steps))
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_update_rejects_non_list_nested_steps(
    service: TestCaseService, mock_client: AsyncMock, update_mocks: None
) -> None:
    steps = [{"action": "Parent", "steps": "not a list"}]
    with pytest.raises(AllureValidationError, match="'steps' must be a list"):
        await service.update_test_case(1, TestCaseUpdate(steps=steps))
    mock_client.update_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_create_rejects_step_without_action(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.create_test_case.return_value = Mock(id=101, name="Test")
    with pytest.raises(AllureValidationError, match="'action' is required"):
        await service.create_test_case("Test", steps=[{"expected": "only expected"}])
    mock_client.create_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_create_rejects_non_string_nested_action(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.create_test_case.return_value = Mock(id=101, name="Test")
    steps = [{"action": "Parent", "steps": [{"action": 123}]}]
    with pytest.raises(AllureValidationError, match="'action' must be a string"):
        await service.create_test_case("Test", steps=steps)
    mock_client.create_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_create_rejects_non_list_nested_steps(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.create_test_case.return_value = Mock(id=101, name="Test")
    steps = [{"action": "Parent", "steps": "not a list"}]
    with pytest.raises(AllureValidationError, match="'steps' must be a list"):
        await service.create_test_case("Test", steps=steps)
    mock_client.create_test_case.assert_not_called()


@pytest.mark.asyncio
async def test_create_creates_nested_steps(service: TestCaseService, mock_client: AsyncMock) -> None:
    mock_client.create_test_case.return_value = Mock(id=101, name="Nested")
    counter = [1000]

    def create_step(*args: object, **kwargs: object) -> ScenarioStepCreatedResponseDto:
        step_id = counter[0]
        counter[0] += 1
        return ScenarioStepCreatedResponseDto(created_step_id=step_id, scenario=None)

    mock_client.create_scenario_step.side_effect = create_step

    steps = [{"action": "Parent", "steps": [{"action": "Child"}]}]
    await service.create_test_case("Nested", steps=steps)

    calls = mock_client.create_scenario_step.call_args_list
    assert len(calls) == 2
    assert calls[0].kwargs["step"].body == "Parent"
    assert calls[0].kwargs["step"].parent_id is None
    assert calls[1].kwargs["step"].body == "Child"
    assert calls[1].kwargs["step"].parent_id == 1000
