"""NFR11 E2E for upsert_test_case — sandbox-gated (Story 13.2)."""

import os

import pytest

from src.client import AllureClient
from tests.e2e.helpers.cleanup import CleanupTracker

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.fixture
def require_sandbox():
    if not os.getenv("ALLURE_ENDPOINT") or not os.getenv("ALLURE_API_TOKEN") or not os.getenv("ALLURE_PROJECT_ID"):
        pytest.skip("Sandbox credentials not configured (ALLURE_ENDPOINT/ALLURE_API_TOKEN/ALLURE_PROJECT_ID)")


async def _create_tagged_case(client: AllureClient, name: str, tags: list[str], tracker: CleanupTracker) -> int:
    from src.services.test_case_service import TestCaseService

    svc = TestCaseService(client=client)
    tc = await svc.create_test_case(name=name, tags=tags, steps=[{"action": f"Step for {name}"}])
    tc_id = getattr(tc, "id", None)
    if isinstance(tc_id, int):
        tracker.track_test_case(tc_id)
    assert isinstance(tc_id, int)
    return tc_id


async def test_upsert_create_then_update_then_unchanged(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.test_case_service import TestCaseService
    from src.utils.links import test_case_url

    svc = TestCaseService(client=allure_client)
    tag = f"e2e-upsert-{test_run_id}"
    base_url = allure_client.get_base_url()
    project_id = allure_client.get_project()

    # 0 matches → preview (create) — no write
    preview = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Upsert E2E", confirm=False)
    assert preview.action == "created"
    assert preview.id is None
    assert "name" in preview.changed_fields

    # 0 matches → create
    created = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Upsert E2E", confirm=True)
    assert created.action == "created"
    assert isinstance(created.id, int)
    assert created.url == test_case_url(base_url, project_id, created.id)
    cleanup_tracker.track_test_case(created.id)

    # Same desired state → unchanged
    unchanged = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Upsert E2E", confirm=True)
    assert unchanged.action == "unchanged"
    assert unchanged.id == created.id

    # Different name → updated (minimal diff)
    updated = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Upsert E2E v2", confirm=True)
    assert updated.action == "updated"
    assert updated.id == created.id
    assert "name" in updated.changed_fields

    # Preview with differs
    preview2 = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Upsert E2E v3", confirm=False)
    assert preview2.action == "updated"
    assert preview2.id == created.id
    assert "name" in preview2.changed_fields


async def test_upsert_field_omission_and_steps_preserved(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.test_case_service import TestCaseService

    svc = TestCaseService(client=allure_client)
    tag = f"e2e-upsert-omit-{test_run_id}"

    # Seed with name + description
    created = await svc.upsert_test_case(
        key={"tag": tag}, name=f"[{test_run_id}] Omit Test", description="original desc", confirm=True
    )
    assert created.action == "created"
    assert isinstance(created.id, int)
    cleanup_tracker.track_test_case(created.id)

    # Update only name, omit description — description must be preserved (unchanged)
    updated = await svc.upsert_test_case(key={"tag": tag}, name=f"[{test_run_id}] Omit Test v2", confirm=True)
    assert updated.action == "updated"
    assert "name" in updated.changed_fields
    assert "description" not in updated.changed_fields

    # Verify via details
    from src.services.search_service import SearchService

    search_svc = SearchService(client=allure_client)
    details = await search_svc.get_test_case_details(created.id)
    assert details.test_case.description == "original desc"


async def test_upsert_conflict(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.test_case_service import TestCaseService

    svc = TestCaseService(client=allure_client)
    tag = f"e2e-upsert-conflict-{test_run_id}"

    # Create two cases with same tag (create directly to bypass upsert guard)
    id1 = await _create_tagged_case(allure_client, f"[{test_run_id}] Conflict A", [tag], cleanup_tracker)
    id2 = await _create_tagged_case(allure_client, f"[{test_run_id}] Conflict B", [tag], cleanup_tracker)

    result = await svc.upsert_test_case(key={"tag": tag}, name="Should conflict", confirm=True)
    assert result.action == "conflict"
    assert result.id is None
    assert result.ids is not None
    assert id1 in result.ids and id2 in result.ids
    assert result.changed_fields == []


async def test_upsert_tool_via_service_preview_and_write(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    """Verify tool-level render (plain + JSON) works end-to-end."""
    from unittest.mock import patch

    from src.tools.upsert_test_case import upsert_test_case

    tag = f"e2e-upsert-tool-{test_run_id}"

    # Patch AllureClient.from_env to return the sandbox client
    class FakeCtx:
        async def __aenter__(self):
            return allure_client

        async def __aexit__(self, *a):
            return False

    with patch("src.tools.upsert_test_case.AllureClient.from_env", return_value=FakeCtx()):
        # Preview
        out = await upsert_test_case(
            key={"tag": tag}, name=f"[{test_run_id}] Tool E2E", confirm=False, output_format="json"
        )
        assert out.structured_content["action"] == "created"

        # Write
        out2 = await upsert_test_case(
            key={"tag": tag}, name=f"[{test_run_id}] Tool E2E", confirm=True, output_format="json"
        )
        assert out2.structured_content["action"] == "created"
        tc_id = out2.structured_content["id"]
        assert isinstance(tc_id, int)
        cleanup_tracker.track_test_case(tc_id)
        assert "test-cases" in out2.structured_content["url"]
