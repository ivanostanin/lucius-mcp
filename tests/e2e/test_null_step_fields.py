"""E2E coverage for GH-524: null step fields must not be saved as the string "None".

NFR11: verification against the sandbox TestOps instance.
"""

import pytest

from src.client import AllureClient
from src.client.generated.models.body_step_dto import BodyStepDto
from src.services.search_service import SearchService
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from tests.e2e.helpers.cleanup import CleanupTracker


def _scenario_body(step: object) -> str | None:
    actual = getattr(step, "actual_instance", None)
    if isinstance(actual, BodyStepDto):
        return actual.body
    return None


def _expected_bodies(scenario: object) -> list[str | None]:
    """Collect bodies of expected-result child steps across top-level action steps."""
    bodies: list[str | None] = []
    for outer in getattr(scenario, "steps", None) or []:
        actual = getattr(outer, "actual_instance", None)
        if actual is None:
            continue
        for child in getattr(actual, "steps", None) or []:
            child_actual = getattr(child, "actual_instance", None)
            if isinstance(child_actual, BodyStepDto):
                bodies.append(child_actual.body)
            else:
                # Fallback for other DTO shapes that still carry a body
                bodies.append(getattr(child_actual, "body", None) if child_actual else None)
    return bodies


@pytest.mark.e2e
async def test_create_null_expected_not_saved_as_none(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """GH-524 NFR11: create with expected=null must not persist the text "None"."""
    service = TestCaseService(client=allure_client)
    name = f"[{test_run_id}] GH-524 create null expected"
    action = f"[{test_run_id}] Open page"

    created = await service.create_test_case(
        name=name,
        steps=[{"action": action, "expected": None}],
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    scenario = await allure_client.get_test_case_scenario(created.id)
    assert scenario.steps is not None and len(scenario.steps) >= 1

    # Top-level action step must be present with correct body, not "None"
    bodies = [_scenario_body(s) for s in scenario.steps]
    assert action in bodies, f"Action step {action!r} not found; got {bodies!r}"
    assert "None" not in bodies, "Null expected was saved as the string 'None'"

    # No expected-result child step with body "None" must exist
    expected_children = _expected_bodies(scenario)
    assert "None" not in expected_children, f"Found unexpected 'None' expected child: {expected_children!r}"

    # get_test_case_details view must also not render "None" as expected
    details = await SearchService(client=allure_client).get_test_case_details(created.id)
    from src.tools.search import _format_test_case_details

    text = _format_test_case_details(details)
    # The formatted details render expected as "action → expected"; ensure "None" does not appear
    # as an expected value for this case (the action itself is unique and non-None).
    assert " → None" not in text, f"Details rendered null expected as text 'None': {text!r}"


@pytest.mark.e2e
async def test_create_missing_expected_not_saved_as_none(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """GH-524 NFR11: create with omitted expected must also not produce "None"."""
    service = TestCaseService(client=allure_client)
    name = f"[{test_run_id}] GH-524 create missing expected"
    action = f"[{test_run_id}] Open page no expected"

    created = await service.create_test_case(
        name=name,
        steps=[{"action": action}],
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    scenario = await allure_client.get_test_case_scenario(created.id)
    bodies = [_scenario_body(s) for s in scenario.steps or []]
    assert action in bodies
    assert "None" not in bodies


@pytest.mark.e2e
async def test_update_null_expected_not_saved_as_none(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """GH-524 NFR11: update with expected=null must not persist the text "None"."""
    service = TestCaseService(client=allure_client)
    name = f"[{test_run_id}] GH-524 update null expected"
    original_action = f"[{test_run_id}] Original"
    updated_action = f"[{test_run_id}] Updated"

    created = await service.create_test_case(
        name=name,
        steps=[{"action": original_action, "expected": "Original expected"}],
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    await service.update_test_case(
        created.id,
        TestCaseUpdate(steps=[{"action": updated_action, "expected": None}]),
    )

    scenario = await allure_client.get_test_case_scenario(created.id)
    bodies = [_scenario_body(s) for s in scenario.steps or []]
    assert updated_action in bodies, f"Updated action not found; got {bodies!r}"
    assert "None" not in bodies
    assert "None" not in _expected_bodies(scenario)


@pytest.mark.e2e
async def test_nested_null_expected_not_saved_as_none(
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """GH-524 NFR11: nested steps with expected=null must not produce "None"."""
    service = TestCaseService(client=allure_client)
    name = f"[{test_run_id}] GH-524 nested null expected"
    parent = f"[{test_run_id}] Parent"
    child = f"[{test_run_id}] Child"

    created = await service.create_test_case(
        name=name,
        steps=[{"action": parent, "expected": None, "steps": [{"action": child, "expected": None}]}],
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    scenario = await allure_client.get_test_case_scenario(created.id)
    bodies = [_scenario_body(s) for s in scenario.steps or []]
    assert parent in bodies
    assert "None" not in bodies
    assert "None" not in _expected_bodies(scenario)
