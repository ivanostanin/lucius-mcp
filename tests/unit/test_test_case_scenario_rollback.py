"""Unit tests for GH-523: scenario rollback on partial step-recreation failure."""

from unittest.mock import AsyncMock, Mock

import pytest

from src.client import AllureClient
from src.client.exceptions import AllureAPIError
from src.client.generated.models import (
    BodyStepDto,
    ScenarioStepCreatedResponseDto,
    TestCaseScenarioV2Dto,
)
from src.client.generated.models.shared_step_scenario_dto_steps_inner import (
    SharedStepScenarioDtoStepsInner,
)
from src.services.attachment_service import AttachmentService
from src.services.test_case_service import TestCaseService
from src.services.test_layer_service import TestLayerService


def _body_wrapper(body: str, expected: str | None = None, sid: int | None = None) -> SharedStepScenarioDtoStepsInner:
    if expected is not None or sid is not None:
        from src.client.client import StepWithExpected

        inst2 = StepWithExpected.model_construct(type="BodyStepDto", body=body, expected_result=expected, id=sid)
        return SharedStepScenarioDtoStepsInner(actual_instance=inst2)
    inst = BodyStepDto.model_construct(type="BodyStepDto", body=body)
    return SharedStepScenarioDtoStepsInner(actual_instance=inst)


@pytest.fixture
def mock_client() -> AsyncMock:
    c = AsyncMock(spec=AllureClient)
    c.api_client = Mock()
    return c


@pytest.fixture
def service(mock_client: AsyncMock) -> TestCaseService:
    return TestCaseService(
        client=mock_client,
        attachment_service=AsyncMock(spec=AttachmentService),
        test_layer_service=AsyncMock(spec=TestLayerService),
    )


@pytest.mark.asyncio
async def test_recreate_rollback_restores_old_steps_on_partial_failure(
    service: TestCaseService, mock_client: AsyncMock
) -> None:
    """When the 2nd POST fails, the error must mention clearing and include old steps."""
    old_scenario = TestCaseScenarioV2Dto(steps=[_body_wrapper("Old 1", sid=10), _body_wrapper("Old 2", sid=11)])
    mock_client.get_test_case_scenario.return_value = old_scenario

    call_count = [0]

    async def create_step_side_effect(*args: object, **kwargs: object) -> ScenarioStepCreatedResponseDto:
        call_count[0] += 1
        if call_count[0] == 2:
            raise AllureAPIError("HTTP 500 on step 2")
        return ScenarioStepCreatedResponseDto(created_step_id=100 + call_count[0], scenario=None)

    mock_client.create_scenario_step.side_effect = create_step_side_effect
    mock_client.update_test_case.return_value = Mock()

    new_steps = [_body_wrapper("New A"), _body_wrapper("New B"), _body_wrapper("New C")]

    with pytest.raises(AllureAPIError, match="Failed to recreate scenario") as exc:
        await service._recreate_scenario(1, new_steps)

    msg = str(exc.value)
    assert "scenario was cleared" in msg.lower()
    assert "Old 1" in msg or "Old 2" in msg


@pytest.mark.asyncio
async def test_recreate_rollback_actually_recreates_old_steps(service: TestCaseService, mock_client: AsyncMock) -> None:
    """After a failure, the service re-creates old steps via _restore_scenario_from_snapshot."""
    old_scenario = TestCaseScenarioV2Dto(steps=[_body_wrapper("Old 1", sid=10), _body_wrapper("Old 2", sid=11)])
    mock_client.get_test_case_scenario.return_value = old_scenario
    mock_client.update_test_case.return_value = Mock()

    async def create_step_side_effect(*args: object, **kwargs: object) -> ScenarioStepCreatedResponseDto:
        raise AllureAPIError("boom")

    mock_client.create_scenario_step.side_effect = create_step_side_effect

    original_restore = service._restore_scenario_from_snapshot
    restore_calls: list[list[dict[str, object]]] = []

    async def capture_restore(test_case_id: int, snapshot_dicts: list[dict[str, object]]) -> None:
        restore_calls.append(snapshot_dicts)

    service._restore_scenario_from_snapshot = capture_restore  # type: ignore[method-assign]

    new_steps = [_body_wrapper("New A")]
    with pytest.raises(AllureAPIError):
        await service._recreate_scenario(1, new_steps)

    assert restore_calls, "Rollback should have been attempted"
    assert any(d.get("action") == "Old 1" for d in restore_calls[0])
    assert any(d.get("action") == "Old 2" for d in restore_calls[0])

    service._restore_scenario_from_snapshot = original_restore  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_recreate_success_verifies_no_leftover_steps(service: TestCaseService, mock_client: AsyncMock) -> None:
    """On success, _verify_scenario deletes stale leftover steps if clear was a no-op."""
    old_scenario = TestCaseScenarioV2Dto(steps=[_body_wrapper("Old 1", sid=10)])
    new_steps = [_body_wrapper("New A")]

    persisted_with_leftover = TestCaseScenarioV2Dto(
        steps=[_body_wrapper("New A", sid=20), _body_wrapper("Old 1", sid=10)]
    )
    persisted_clean = TestCaseScenarioV2Dto(steps=[_body_wrapper("New A", sid=20)])

    call_idx = [0]

    async def get_scenario_side_effect(test_case_id: int) -> TestCaseScenarioV2Dto:
        call_idx[0] += 1
        if call_idx[0] == 1:
            return old_scenario
        if call_idx[0] == 2:
            return persisted_with_leftover
        return persisted_clean

    mock_client.get_test_case_scenario.side_effect = get_scenario_side_effect
    mock_client.update_test_case.return_value = Mock()
    mock_client.create_scenario_step.return_value = ScenarioStepCreatedResponseDto(created_step_id=20, scenario=None)
    mock_client.delete_scenario_step.return_value = None

    await service._recreate_scenario(1, new_steps)

    assert mock_client.delete_scenario_step.called
    deleted_ids = [c.args[0] for c in mock_client.delete_scenario_step.call_args_list]
    assert 10 in deleted_ids


def test_snapshot_helpers_round_trip() -> None:
    """_snapshot_step_dict / _snapshot_scenario_dicts produce action dicts usable by the builder."""
    wrappers = [
        _body_wrapper("Step 1", expected="Exp 1"),
        _body_wrapper("Step 2"),
    ]
    scenario = TestCaseScenarioV2Dto(steps=wrappers)
    dicts = TestCaseService._snapshot_scenario_dicts(scenario)
    assert len(dicts) == 2
    assert dicts[0]["action"] == "Step 1"
    assert dicts[0]["expected"] == "Exp 1"
    assert dicts[1]["action"] == "Step 2"
