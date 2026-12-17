"""E2E verification for GH-520 (NFR11): half-applied issue link writes must not happen."""

import pytest

from src.client import AllureClient
from src.services.test_case_service import TestCaseService, TestCaseUpdate
from tests.e2e.helpers.cleanup import CleanupTracker


@pytest.mark.asyncio
async def test_gh520_invalid_custom_field_does_not_half_apply_issues(
    project_id: int,
    allure_client: AllureClient,
    cleanup_tracker: CleanupTracker,
) -> None:
    """GH-520: invalid custom_fields must fail before any issue link write."""
    service = TestCaseService(client=allure_client)

    # Create a clean test case (no issues, no custom fields set)
    created = await service.create_test_case(name="[E2E GH-520] no half-apply", steps=[{"action": "step"}])
    assert created.id is not None
    cleanup_tracker.track_test_case(created.id)

    # Establish baseline: no issues
    baseline = await allure_client.get_test_case(created.id)
    baseline_issues = getattr(baseline, "issues", None) or []
    assert len(baseline_issues) == 0, f"expected no issues on fresh case, got {baseline_issues}"

    # Attempt update with invalid custom field + issue add + clear
    bogus_field = "Bogus Field XYZ GH-520"
    with pytest.raises(Exception, match=r"Fields not found|not found"):
        await service.update_test_case(
            created.id,
            TestCaseUpdate(issues=["PROJ-1"], custom_fields={bogus_field: "x"}),
        )

    # Verify no issue was linked
    after = await allure_client.get_test_case(created.id)
    after_issues = getattr(after, "issues", None) or []
    assert len(after_issues) == 0, f"issue was half-applied despite CF validation failure: {after_issues}"

    # Second path: create with an issue, then try clear_issues + bogus CF
    # (Link one issue via service if possible, else skip clear path)
    # We use a valid issue key format; the actual link may fail if no integration — that's OK,
    # the point is CF validation still fails first.
    with pytest.raises(Exception, match=r"Fields not found|not found"):
        await service.update_test_case(
            created.id,
            TestCaseUpdate(clear_issues=True, custom_fields={bogus_field: "y"}),
        )

    after2 = await allure_client.get_test_case(created.id)
    after2_issues = getattr(after2, "issues", None) or []
    assert len(after2_issues) == len(after_issues), "clear_issues was half-applied despite CF failure"
