"""E2E coverage for test case step validation and nested creation."""

import pytest

from src.client import AllureClient
from src.client.exceptions import AllureValidationError
from src.client.generated.models.body_step_dto import BodyStepDto
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from tests.e2e.helpers.cleanup import CleanupTracker


async def test_create_test_case_persists_nested_steps(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    service = TestCaseService(client=allure_client)
    parent_action = f"[{test_run_id}] Parent action"
    child_action = f"[{test_run_id}] Nested child action"

    created_case = await service.create_test_case(
        name=f"[{test_run_id}] Nested steps",
        steps=[{"action": parent_action, "steps": [{"action": child_action}]}],
    )
    assert created_case.id is not None
    cleanup_tracker.track_test_case(created_case.id)

    scenario = await allure_client.get_test_case_scenario(created_case.id)
    assert scenario.steps is not None

    parent = next(
        (
            step.actual_instance
            for step in scenario.steps
            if isinstance(step.actual_instance, BodyStepDto) and step.actual_instance.body == parent_action
        ),
        None,
    )
    assert parent is not None, f"Parent step {parent_action!r} was not persisted"

    child_steps = getattr(parent, "steps", None)
    assert child_steps is not None
    assert any(
        isinstance(step.actual_instance, BodyStepDto) and step.actual_instance.body == child_action
        for step in child_steps
    ), f"Nested child step {child_action!r} was not persisted under its parent"


async def test_create_test_case_rejects_step_without_action(
    allure_client: AllureClient,
    test_run_id: str,
) -> None:
    service = TestCaseService(client=allure_client)

    with pytest.raises(AllureValidationError, match="'action' is required"):
        await service.create_test_case(
            name=f"[{test_run_id}] Actionless step is rejected",
            steps=[{"expected": "This must not be silently dropped"}],
        )


async def test_update_test_case_rejects_non_string_action_without_changing_steps(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    service = TestCaseService(client=allure_client)
    original_action = f"[{test_run_id}] Original action"
    created_case = await service.create_test_case(
        name=f"[{test_run_id}] Invalid update is rejected",
        steps=[{"action": original_action}],
    )
    assert created_case.id is not None
    cleanup_tracker.track_test_case(created_case.id)

    with pytest.raises(AllureValidationError, match="'action' must be a string"):
        await service.update_test_case(created_case.id, TestCaseUpdate(steps=[{"action": 123}]))

    scenario = await allure_client.get_test_case_scenario(created_case.id)
    assert scenario.steps is not None
    assert any(
        isinstance(step.actual_instance, BodyStepDto) and step.actual_instance.body == original_action
        for step in scenario.steps
    ), "Rejected update changed or removed the existing step"
