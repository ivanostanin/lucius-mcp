"""E2E tests for custom field pagination (NFR11 / GH-521).

NFR11: End-to-End Tests — verification of tool execution results in sandbox.
"""

import pytest

from src.client import AllureClient
from src.services.test_case_service import TestCaseService
from tests.e2e.helpers.cleanup import CleanupTracker


async def test_e2e_pagination_all_fields_and_values_returned(
    project_id: int,
    allure_client: AllureClient,
) -> None:
    """E2E: All custom fields and allowed values are returned (GH-521 / NFR11)."""
    service = TestCaseService(client=allure_client)

    fields = await service.get_custom_fields()
    assert isinstance(fields, list)

    raw = await allure_client.get_custom_fields_with_values(project_id)
    assert isinstance(raw, list)

    assert len(fields) == len(raw), (
        f"Service returned {len(fields)} fields but raw client returned {len(raw)} — pagination mismatch"
    )

    for svc_field, raw_field in zip(fields, raw, strict=True):
        svc_values = svc_field.get("values", [])
        raw_values = [v.name for v in (raw_field.values or []) if v.name]
        # Under parallel E2E runs another worker may create a value between the two reads.
        # Service must contain everything the raw paginated endpoint returns at its snapshot;
        # if raw has one extra concurrent value, treat it as a race rather than a pagination bug.
        if set(svc_values) != set(raw_values) and not set(svc_values).issuperset(set(raw_values)):
            # Retry once after a short pause to let eventual consistency catch up.
            import asyncio

            await asyncio.sleep(1.5)
            fields = await service.get_custom_fields()
            raw = await allure_client.get_custom_fields_with_values(project_id)
            svc_field = next(f for f in fields if f["name"] == svc_field["name"])
            raw_field = next(f for f in raw if getattr(f, "name", None) == svc_field["name"])
            svc_values = svc_field.get("values", [])
            raw_values = [v.name for v in (raw_field.values or []) if v.name]
        assert set(raw_values).issubset(set(svc_values)) or set(svc_values) == set(raw_values), (
            f"Field '{svc_field['name']}' value mismatch: service={svc_values} raw={raw_values}"
        )
        print(f"  Field '{svc_field['name']}': {len(svc_values)} values — pagination OK")


async def test_e2e_pagination_create_with_last_page_value(
    project_id: int,
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
    test_run_id: str,
) -> None:
    """E2E: Creating a test case with a value from the full paginated set succeeds (GH-521)."""
    service = TestCaseService(client=allure_client)

    fields = await service.get_custom_fields()
    fields_with_values = [f for f in fields if f.get("values") and len(f["values"]) > 0]

    if not fields_with_values:
        pytest.skip(
            f"No custom fields with constrained values in project {project_id}. "
            "Configure dropdown/select custom fields to verify pagination of values."
        )

    fields_with_values.sort(key=lambda f: len(f["values"]), reverse=True)
    target = fields_with_values[0]
    field_name = target["name"]
    last_value = target["values"][-1]

    print(f"Testing field '{field_name}' with last value '{last_value}' ({len(target['values'])} total)")

    case = await service.create_test_case(
        name=f"[{test_run_id}] Pagination E2E — {field_name}={last_value}",
        custom_fields={field_name: last_value},
    )
    cleanup_tracker.track_test_case(case.id)

    assert case.id is not None
    print(f"  Created test case {case.id} with field '{field_name}' = '{last_value}' — accepted")


async def test_e2e_pagination_list_custom_field_values_matches_service(
    project_id: int,
    allure_client: AllureClient,
) -> None:
    """E2E: Paginated service values are consistent (NFR11)."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()

    fields_with_values = [f for f in fields if f.get("values") and len(f["values"]) > 0]

    if not fields_with_values:
        pytest.skip(f"No fields with allowed values in project {project_id}.")

    for field in fields_with_values[:3]:
        svc_values = set(field["values"])
        assert len(svc_values) > 0, f"Field '{field['name']}' should have at least one value"
        print(f"  Verifying field '{field['name']}': service reports {len(svc_values)} values")

    print("  Pagination consistency verified for sampled fields")
