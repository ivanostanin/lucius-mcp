"""E2E: a test case created from uploaded autotest results shows the steps of its latest result."""

import asyncio
import json
import time
import uuid

import pytest

from src.client import AllureClient
from src.services.launch_service import LaunchService
from src.tools.search import get_test_case_details
from tests.e2e.helpers.cleanup import CleanupTracker

RESULT_TIMEOUT_SECONDS = 90.0


def _step(name: str, start: int, stop: int, steps: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {"name": name, "status": "passed", "stage": "finished", "start": start, "stop": stop, "steps": steps or []}


async def _wait_for_test_case_id(service: LaunchService, launch_id: int, result_name: str) -> int:
    """TestOps creates the test case of an uploaded result asynchronously."""
    deadline = time.monotonic() + RESULT_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        results = await service.list_launch_test_results(launch_id)
        for item in results.items:
            if item.name == result_name and item.test_case_id is not None:
                return item.test_case_id
        await asyncio.sleep(2)
    pytest.fail(
        f"No test case for result '{result_name}' appeared in launch {launch_id} within {RESULT_TIMEOUT_SECONDS:.0f}s. "
        "The project must create test cases from uploaded autotest results."
    )


async def test_get_test_case_details_returns_the_steps_of_the_last_result(
    allure_client: AllureClient,
    project_id: int,
    test_run_id: str,
    cleanup_tracker: CleanupTracker,
) -> None:
    """The tool returns the latest result's steps for a test case that has no scenario of its own."""
    service = LaunchService(client=allure_client)
    launch = await service.create_launch(name=f"[{test_run_id}] E2E Details From Last Run")
    assert launch.id is not None
    cleanup_tracker.track_launch(launch.id)

    now_ms = int(time.time() * 1000)
    result_uuid = str(uuid.uuid4())
    result_name = f"[{test_run_id}] imported from autotest results"
    result_payload = {
        "uuid": result_uuid,
        "historyId": result_uuid,
        "name": result_name,
        "fullName": f"e2e.details_from_last_result.{test_run_id}",
        "status": "passed",
        "stage": "finished",
        "start": now_ms,
        "stop": now_ms + 100,
        "labels": [
            {"name": "host", "value": "e2e-runner"},
            {"name": "thread", "value": test_run_id},
            {"name": "language", "value": "python"},
            {"name": "framework", "value": "pytest"},
            {"name": "suite", "value": "details-from-last-run"},
        ],
        "steps": [
            _step("Open the page", now_ms, now_ms + 40, [_step("Click the menu", now_ms + 10, now_ms + 30)]),
            _step("Check the title", now_ms + 40, now_ms + 80),
        ],
    }
    await service.upload_results_to_launch(
        launch_id=launch.id,
        files=[(f"{result_uuid}-result.json", json.dumps(result_payload).encode("utf-8"))],
    )

    test_case_id = await _wait_for_test_case_id(service, launch.id, result_name)
    cleanup_tracker.track_test_case(test_case_id, purge=True)
    # TestOps lists a result in the history of its test case once the launch is closed.
    await service.close_launch(launch.id)

    # The test case has no scenario of its own: this is the empty list the tool used to return.
    assert not (await allure_client.get_test_case_scenario(test_case_id)).steps

    output = await get_test_case_details(test_case_id=test_case_id, project_id=project_id, output_format="json")
    payload = output.structured_content
    assert payload["id"] == test_case_id
    assert payload["steps_source"] == "last_result"
    assert [step["action"] for step in payload["steps"]] == ["Open the page", "Check the title"]
    assert [child["action"] for child in payload["steps"][0]["steps"]] == ["Click the menu"]

    plain = await get_test_case_details(test_case_id=test_case_id, project_id=project_id, output_format="plain")
    assert "**Steps (from the latest test result):**" in plain
    assert "1. Open the page" in plain
    assert "1.1. Click the menu" in plain
    assert "2. Check the title" in plain
