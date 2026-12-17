"""NFR11 E2E: GH-511 create_test_case with precondition, expected_result and links."""

import re

import pytest

from src.client import AllureClient
from src.services.test_case_service import TestCaseService
from src.tools.create_test_case import create_test_case
from tests.e2e.helpers.cleanup import CleanupTracker


@pytest.mark.asyncio
async def test_create_test_case_with_precondition_expected_result_and_links(
    project_id: int,
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """NFR11: create_test_case sets case-level precondition, expected_result and links and reads them back.

    Uses the tool layer for creation (as callers do) and verifies via
    service.get_test_case which reads the live TestOps project (sandbox).
    """
    name = f"[{test_run_id}] GH-511 precondition/expected/links E2E"
    precondition = "Given user is authenticated and project exists"
    expected_result = "Dashboard is visible and all widgets load"
    links = [
        {"name": "Jira PROJ-1", "url": "https://example.com/browse/PROJ-1", "type": "issue"},
        {"name": "Spec", "url": "https://example.com/spec"},
    ]

    # Create via tool — mirrors external callers syncing from a repo
    result_msg = await create_test_case(
        name=name,
        precondition=precondition,
        expected_result=expected_result,
        links=links,
        project_id=project_id,
        output_format="plain",
    )

    assert "Created Test Case ID:" in result_msg
    match = re.search(r"ID: (\d+)", str(result_msg))
    assert match, f"Could not extract ID from: {result_msg}"
    test_case_id = int(match.group(1))
    cleanup_tracker.track_test_case(test_case_id)

    # Read back via service (NFR11 sandbox verification)
    service = TestCaseService(client=allure_client)
    fetched = await service.get_test_case(test_case_id)

    assert fetched.id == test_case_id
    assert fetched.name == name
    assert fetched.precondition == precondition
    assert fetched.expected_result == expected_result

    assert fetched.links is not None
    fetched_links = {(lnk.name, lnk.url, lnk.type) for lnk in fetched.links}
    for link in links:
        assert (link["name"], link["url"], link.get("type")) in fetched_links, (
            f"Link {link} not found in {fetched_links}"
        )
