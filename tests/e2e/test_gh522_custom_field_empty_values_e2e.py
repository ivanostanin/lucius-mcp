"""NFR11 E2E: GH-522 custom field validation with live TestOps."""

import pytest

from src.client.exceptions import AllureValidationError
from src.services.test_case_service import TestCaseService
from tests.e2e.helpers.cleanup import CleanupTracker


async def test_e2e_unknown_value_refused_and_opt_in(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
):
    """E2E: unknown value refused by default, accepted with allow_new_values=True."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()
    fields_with_values = [f for f in fields if f.get("values")]
    if not fields_with_values:
        pytest.skip(f"No custom fields with values in project {project_id} — cannot test GH-522")
    target = fields_with_values[0]
    field_name = target["name"]
    allowed = target["values"]
    if not allowed:
        pytest.skip(f"Field {field_name} has empty allowed values — need constrained field")
    invalid_value = f"GH522_INVALID_{field_name}_UNIQUE"
    assert invalid_value not in allowed
    with pytest.raises(AllureValidationError) as exc:
        await service.create_test_case(name="GH522 E2E refused", custom_fields={field_name: invalid_value})
    msg = str(exc.value)
    assert field_name in msg
    assert "Allowed:" in msg
    created = await service.create_test_case(
        name="GH522 E2E opt-in", custom_fields={field_name: invalid_value}, allow_new_values=True
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)


async def test_e2e_missing_field_suggests_and_lists_available(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
):
    """E2E: missing field error lists available fields and suggests close matches."""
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


async def test_e2e_empty_field_requires_opt_in(
    project_id: int,
    allure_client,
    cleanup_tracker: CleanupTracker,
):
    """E2E: field with no predefined values requires allow_new_values."""
    service = TestCaseService(client=allure_client)
    fields = await service.get_custom_fields()
    empty_fields = [f for f in fields if not f.get("values")]
    if not empty_fields:
        pytest.skip(
            f"No free-text custom fields (empty values) in project {project_id} — GH-522 empty-field case not testable"
        )
    field_name = empty_fields[0]["name"]
    test_value = "GH522_EMPTY_FIELD_VALUE"
    with pytest.raises(AllureValidationError) as exc:
        await service.create_test_case(name="GH522 E2E empty refused", custom_fields={field_name: test_value})
    msg = str(exc.value)
    assert "no predefined values" in msg.lower()
    assert "allow_new_values" in msg.lower()
    created = await service.create_test_case(
        name="GH522 E2E empty opt-in", custom_fields={field_name: test_value}, allow_new_values=True
    )
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)
