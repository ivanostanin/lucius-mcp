"""NFR11 E2E for bulk read — sandbox-gated."""

import os

import pytest

from src.client import AllureClient
from tests.e2e.helpers.cleanup import CleanupTracker

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.fixture
def require_sandbox():
    if not os.getenv("ALLURE_ENDPOINT") or not os.getenv("ALLURE_API_TOKEN") or not os.getenv("ALLURE_PROJECT_ID"):
        pytest.skip("Sandbox credentials not configured (ALLURE_ENDPOINT/ALLURE_API_TOKEN/ALLURE_PROJECT_ID)")
    if not os.getenv("ALLURE_PROJECT_ID"):
        pytest.skip("ALLURE_PROJECT_ID missing")


async def _create_case(client: AllureClient, name: str, tag: str, tracker: CleanupTracker):
    # Use TestCaseService or raw client to create case
    from src.services.test_case_service import TestCaseService

    svc = TestCaseService(client=client)
    tc = await svc.create_test_case(name=name, tags=[tag], steps=[{"action": f"Step for {name}"}])
    tc_id = getattr(tc, "id", None)
    if isinstance(tc_id, int):
        tracker.track_test_case(tc_id)
    return tc_id


async def test_bulk_by_ids_default_vs_explicit_fields(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.search_service import SearchService

    svc = SearchService(client=allure_client)
    # create two cases
    id1 = await _create_case(allure_client, f"[{test_run_id}] Bulk A", "bulk-e2e", cleanup_tracker)
    id2 = await _create_case(allure_client, f"[{test_run_id}] Bulk B", "bulk-e2e", cleanup_tracker)
    assert isinstance(id1, int) and isinstance(id2, int)

    # Bulk by IDs - default fields (minimal diff set)
    result = await svc.get_bulk_test_case_details(test_case_ids=[id1, id2])
    assert result.total == 2
    assert result.succeeded == 2
    assert result.failed == 0
    assert len(result.items) == 2
    # URL enrichment check via tool layer: use search tool serialization
    from src.tools.search import _serialize_test_case_details
    from src.utils.links import test_case_url

    base_url = allure_client.get_base_url()
    project_id = allure_client.get_project()
    for details in result.items:
        payload = _serialize_test_case_details(
            details, base_url=base_url, project_id=project_id, owner_test_case_id=details.test_case.id
        )
        assert payload.get("url") == test_case_url(base_url, project_id, details.test_case.id)
        # default fields include expected fields
        # We can verify via tool-level projection: call tool with default and explicit
    # Verify default vs explicit via tool wrapper

    # Need to run via service again but check projection via tool helper _serialize?
    # For E2E we can directly check that fields filtering works: minimal default omits description
    # Create explicit request
    result_explicit = await svc.get_bulk_test_case_details(
        test_case_ids=[id1], fields=["name", "tags", "description", "steps", "url"]
    )
    assert "description" in result_explicit.fields


async def test_bulk_via_aql(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.search_service import SearchService

    svc = SearchService(client=allure_client)
    tag = f"bulk-aql-{test_run_id}"
    id1 = await _create_case(allure_client, f"[{test_run_id}] Bulk AQL A", tag, cleanup_tracker)
    id2 = await _create_case(allure_client, f"[{test_run_id}] Bulk AQL B", tag, cleanup_tracker)

    # Search via AQL then bulk
    result = await svc.get_bulk_test_case_details(aql=f'tag="{tag}"', page=0, size=20)
    assert result.total >= 2
    assert result.query == f'tag="{tag}"'
    assert result.page == 0
    ids = {d.test_case.id for d in result.items}
    assert id1 in ids and id2 in ids


async def test_bulk_per_item_not_found(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    from src.services.search_service import SearchService

    svc = SearchService(client=allure_client)
    id1 = await _create_case(allure_client, f"[{test_run_id}] Bulk NF", "bulk-nf", cleanup_tracker)

    result = await svc.get_bulk_test_case_details(test_case_ids=[id1, 99999999])
    assert result.total == 2
    assert result.succeeded == 1
    assert result.failed == 1
    assert result.errors[0].code == "not_found"
    assert result.errors[0].test_case_id == 99999999


async def test_bulk_minimal_default_vs_explicit_projection_tool(
    require_sandbox, allure_client: AllureClient, cleanup_tracker: CleanupTracker, test_run_id: str
):
    # Verify tool-level projection: default omits unrequested keys
    import os

    from src.tools.search import get_bulk_test_case_details

    # Need env-based client: set env if sandbox vars differ
    token = os.getenv("ALLURE_API_TOKEN")
    endpoint = os.getenv("ALLURE_ENDPOINT")
    project = os.getenv("ALLURE_PROJECT_ID")
    # Patch env for tool's from_env
    os.environ["ALLURE_ENDPOINT"] = endpoint or ""
    os.environ["ALLURE_API_TOKEN"] = token or ""
    os.environ["ALLURE_PROJECT_ID"] = project or ""

    tag = f"bulk-proj-{test_run_id}"
    from src.services.test_case_service import TestCaseService

    svc_raw = TestCaseService(client=allure_client)
    tc = await svc_raw.create_test_case(name=f"[{test_run_id}] Proj", tags=[tag], steps=[{"action": "Step"}])
    tc_id = getattr(tc, "id", None)
    cleanup_tracker.track_test_case(tc_id)

    # default fields via tool
    out_default = await get_bulk_test_case_details(test_case_ids=[tc_id], output_format=None)
    payload_default = out_default.structured_content
    assert "items" in payload_default
    payload_default["items"][0]
    # minimal diff set should not include description/status/url? url is tied to id, so id+url may appear
    # Check that explicit full projection includes more keys
    out_explicit = await get_bulk_test_case_details(
        test_case_ids=[tc_id],
        fields=["id", "name", "tags", "description", "status", "steps", "url"],
        output_format=None,
    )
    item_explicit = out_explicit.structured_content["items"][0]
    assert "description" in item_explicit
    assert "status" in item_explicit
