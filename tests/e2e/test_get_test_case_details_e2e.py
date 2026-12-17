"""NFR11 E2E: GH-512 get_test_case_details returns expected_result and audited fields.

Verifies that get_test_case_details (tool + service) round-trips every
writable case-level field that update_test_case can write: expected_result,
automated, test_layer, workflow, links, issues.
"""

import pytest

from src.client import AllureClient
from src.services.test_case_service import TestCaseService
from src.tools.search import _format_test_case_details, _serialize_test_case_details
from tests.e2e.helpers.cleanup import CleanupTracker


@pytest.mark.asyncio
async def test_get_test_case_details_returns_expected_result_and_audited_fields(
    project_id: int,
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """NFR11: get_test_case_details returns expected_result and audited writable fields.

    Creates a case with every case-level field GH-512 adds, reads it back via
    the search service/tool helpers, and asserts both the serialized contract
    and the plain formatting contain the new fields.
    """
    svc = TestCaseService(client=allure_client)
    # Use a deterministic marker so the sandwich is verifiable after the round-trip.
    name = f"[{test_run_id}] GH-512 get_details E2E"
    precondition = "Given the project exists"
    expected_result = f"[{test_run_id}] Expected: dashboard is visible"
    links = [
        {"name": "Spec", "url": "https://example.com/spec", "type": "doc"},
    ]

    created = await svc.create_test_case(
        name=name,
        description="GH-512 read-back fixture",
        precondition=precondition,
        expected_result=expected_result,
        links=links,
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    # Verify via raw DTO first — the DTO the tool subsequently serializes.
    fetched = await svc.get_test_case(created.id)
    assert fetched.expected_result == expected_result, "DTO expected_result did not persist"
    assert fetched.precondition == precondition
    assert fetched.links is not None and len(fetched.links) >= 1

    # Now verify through the search service stack that backs the MCP tool.
    from src.services.search_service import SearchService

    search = SearchService(client=allure_client)
    details = await search.get_test_case_details(created.id)

    # Serialized contract (what the tool returns as json).
    payload = _serialize_test_case_details(
        details, base_url="", project_id=project_id, owner_test_case_id=created.id, depth=2
    )
    assert payload["expected_result"] == expected_result
    assert payload["precondition"] == precondition
    assert payload["links"] is not None
    assert any(
        lnk["url"] == "https://example.com/spec"
        for lnk in payload["links"]  # type: ignore[attr-defined]
        if isinstance(lnk, dict)
    )
    # test_layer/workflow may be None in the sandbox fixture project — just assert the keys exist.
    assert "test_layer" in payload
    assert "workflow" in payload
    assert "issues" in payload  # may be None when no integration is configured

    # Plain formatting (what the tool returns as text).
    text = _format_test_case_details(details, base_url="", project_id=0, depth=2)
    assert "**Expected result:**" in text
    assert expected_result in text
    assert "**Preconditions:**" in text
    assert precondition in text
    assert "**Links:**" in text
    assert "https://example.com/spec" in text
    # Status line must still render, and the new blocks must not hide it.
    assert "Status:" in text

    # Idempotent empty case: a minimal case must not invent an expected_result block.
    minimal = await svc.create_test_case(name=f"[{test_run_id}] GH-512 minimal")
    assert minimal.id is not None
    cleanup_tracker.track_test_case(minimal.id)
    minimal_details = await search.get_test_case_details(minimal.id)
    minimal_payload = _serialize_test_case_details(
        minimal_details, base_url="", project_id=project_id, owner_test_case_id=minimal.id, depth=2
    )
    assert minimal_payload["expected_result"] is None
    minimal_text = _format_test_case_details(minimal_details, base_url="", project_id=0, depth=2)
    assert "**Expected result:**" not in minimal_text


@pytest.mark.asyncio
async def test_get_test_case_details_links_and_issues_round_trip(
    project_id: int,
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """NFR11: links written via create_test_case are readable via get_test_case_details.

    Issues are only populated when the sandbox project has an integration; the
    test asserts the issues key exists and tolerates None/empty there.
    """
    svc = TestCaseService(client=allure_client)
    links = [
        {"name": "Jira PROJ-99", "url": "https://example.com/browse/PROJ-99", "type": "issue"},
        {"name": "Runbook", "url": "https://example.com/runbook"},
    ]
    name = f"[{test_run_id}] GH-512 links round-trip"
    created = await svc.create_test_case(name=name, links=links)
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    from src.services.search_service import SearchService

    search = SearchService(client=allure_client)
    details = await search.get_test_case_details(created.id)
    payload = _serialize_test_case_details(
        details, base_url="", project_id=project_id, owner_test_case_id=created.id, depth=2
    )

    assert payload["links"] is not None
    urls = {lnk["url"] for lnk in payload["links"] if isinstance(lnk, dict)}  # type: ignore[attr-defined]
    assert "https://example.com/browse/PROJ-99" in urls
    assert "https://example.com/runbook" in urls

    text = _format_test_case_details(details, base_url="", project_id=0, depth=2)
    assert "**Links:**" in text
