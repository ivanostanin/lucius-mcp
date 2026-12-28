"""NFR11 E2E: GH-522 custom field validation with live TestOps.

Allure TestOps has only single-select and multi-select custom fields — every
field in a real project has a non-empty allowed-values list. There is no
free-text/empty-values field type, so the "field has no predefined values"
branch is unit-test only and is not covered here.

This file tests the behavior that is observable on a live instance:
* valid values round-trip (create → read-back)
* unknown values rejected (with field name + allowed list)
* opt-in ``allow_new_values=True`` persists the new value (read-back)
* missing field name suggests close matches and lists available fields
"""

import uuid

import pytest

from src.client.exceptions import AllureValidationError
from src.services.test_case_service import TestCaseService
from tests.e2e.helpers.cleanup import CleanupTracker


async def test_e2e_valid_value_round_trips(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
) -> None:
    """Valid select values persist and are readable via get_test_case_custom_fields_values."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()
    with_values = [f for f in fields if f.get("values")]
    if not with_values:
        pytest.skip(f"No constrained custom fields in project {project_id} — cannot test GH-522 round-trip")
    target = with_values[0]
    field_name = target["name"]
    allowed = target["values"]
    assert allowed, f"Field {field_name} has empty allowed values — need constrained field"
    valid_value = allowed[0]

    created = await service.create_test_case(
        name=f"GH522 E2E round-trip {field_name}",
        custom_fields={field_name: valid_value},
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    stored = await service.get_test_case_custom_fields_values(created.id)
    assert field_name in stored, f"Expected CF {field_name!r} in {stored}"
    got = stored[field_name]
    got_list = got if isinstance(got, list) else [got]
    assert valid_value in got_list, f"Expected {valid_value!r} in {got!r}"


async def test_e2e_unknown_value_refused_and_opt_in(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
) -> None:
    """Unknown value rejected by default; accepted with allow_new_values=True and persisted."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()
    with_values = [f for f in fields if f.get("values")]
    if not with_values:
        pytest.skip(f"No constrained custom fields in project {project_id} — cannot test GH-522")
    # Prefer a single-select field so the value round-trip shape is scalar.
    # Fall back to any field if single_select is not exposed / all are multi.
    resolved = await service._get_resolved_custom_fields(project_id)
    candidate_names = [f["name"] for f in with_values if f["name"].lower() != "brand"]
    if not candidate_names:
        pytest.skip("No non-Brand constrained custom fields available — Brand is polluted, need another field")
    single_names = [n for n in candidate_names if resolved.get(n, {}).get("single_select") is True]
    target_name = (single_names or candidate_names)[0]
    target_info = resolved[target_name]
    allowed = target_info["values"]
    assert allowed, f"Field {target_name} has empty allowed values"

    invalid_value = f"GH522_UNKNOWN_{target_name}_{uuid.uuid4().hex[:8]}"
    assert invalid_value not in allowed
    cleanup_tracker.track_custom_field_value_name(invalid_value)

    with pytest.raises(AllureValidationError) as exc:
        await service.create_test_case(name="GH522 E2E unknown refused", custom_fields={target_name: invalid_value})
    msg = str(exc.value)
    assert target_name in msg
    assert "Allowed:" in msg or "allowed" in msg.lower()

    created = await service.create_test_case(
        name=f"GH522 E2E opt-in {target_name}",
        custom_fields={target_name: invalid_value},
        allow_new_values=True,
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    stored = await service.get_test_case_custom_fields_values(created.id)
    assert target_name in stored
    got = stored[target_name]
    got_list = got if isinstance(got, list) else [got]
    assert invalid_value in got_list, f"Opt-in value not persisted: expected {invalid_value!r} in {got!r}"


async def test_e2e_multi_select_multi_values_round_trip(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
) -> None:
    """Multi-select field: setting multiple valid values round-trips as a list."""
    service = TestCaseService(client=allure_client)
    resolved = await service._get_resolved_custom_fields(project_id)
    # Allure multi-select = single_select is False / None-ish; we use explicit False check
    # and fall back to a field with at least 2 allowed values if single_select is not populated.
    multi_candidates = [
        name
        for name, info in resolved.items()
        if info.get("single_select") is False and len(info.get("values", [])) >= 2
    ]
    if not multi_candidates:
        multi_candidates = [
            name
            for name, info in resolved.items()
            if len(info.get("values", [])) >= 2 and info.get("single_select") is not True
        ]
    if not multi_candidates:
        pytest.skip(f"No multi-select custom field with >=2 values in project {project_id}")
    field_name = multi_candidates[0]
    allowed = resolved[field_name]["values"]
    values = allowed[:2]

    created = await service.create_test_case(
        name=f"GH522 E2E multi-select {field_name}",
        custom_fields={field_name: values},
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    stored = await service.get_test_case_custom_fields_values(created.id)
    assert field_name in stored
    got = stored[field_name]
    assert isinstance(got, list), f"Multi-select should round-trip as list, got {got!r}"
    assert set(values).issubset(set(got)), f"Expected {values!r} subset of {got!r}"


async def test_e2e_missing_field_suggests_and_lists_available(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
) -> None:
    """Missing field error lists available fields and suggests close matches."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()
    if not fields:
        pytest.skip(f"No custom fields in project {project_id}")
    real_name = fields[0]["name"]
    typo = real_name.lower() if real_name.lower() != real_name else real_name + "_typo_GH522"
    with pytest.raises(AllureValidationError) as exc:
        await service.create_test_case(name="GH522 E2E missing", custom_fields={typo: "v"})
    msg = str(exc.value)
    assert "Available custom fields" in msg
    assert real_name in msg
    assert "Did you mean" in msg
