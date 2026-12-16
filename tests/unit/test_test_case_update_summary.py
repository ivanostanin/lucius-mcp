from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.client import AllureClient, TestCaseDtoWithCF
from src.client.client import BodyStepDtoWithSteps
from src.client.exceptions import AllureValidationError
from src.client.generated.models.attachment_step_dto import AttachmentStepDto
from src.client.generated.models.body_step_dto import BodyStepDto
from src.client.generated.models.shared_step_scenario_dto_steps_inner import SharedStepScenarioDtoStepsInner
from src.client.generated.models.test_case_scenario_v2_dto import TestCaseScenarioV2Dto
from src.services.test_case_service import TestCaseService, TestCaseUpdate


def _case(**values: object) -> TestCaseDtoWithCF:
    defaults: dict[str, object] = {
        "id": 10,
        "name": "same",
        "description": "same",
        "precondition": "same",
        "automated": False,
        "expected_result": "same",
        "status": SimpleNamespace(id=1),
        "test_layer": SimpleNamespace(id=1),
        "workflow": SimpleNamespace(id=1),
        "tags": [],
        "links": [],
        "custom_fields": [],
        "issues": [],
    }
    defaults.update(values)
    return TestCaseDtoWithCF.model_construct(**defaults)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "before", "after", "expected"),
    [
        ("name", "old", "new", "name='new'"),
        ("description", "old", "new", "description"),
        ("precondition", "old", "new", "precondition updated"),
        ("automated", False, True, "automated=True"),
        ("expected_result", "old", "new", "expected result updated"),
        ("status", SimpleNamespace(id=1), SimpleNamespace(id=2), "status updated"),
        ("test_layer", SimpleNamespace(id=1), SimpleNamespace(id=2), "test layer updated"),
        ("workflow", SimpleNamespace(id=1), SimpleNamespace(id=2), "workflow updated"),
        ("tags", [SimpleNamespace(name="old")], [SimpleNamespace(name="new")], "tags updated"),
        (
            "links",
            [{"name": "old", "url": "https://old.example"}],
            [{"name": "new", "url": "https://new.example"}],
            "links updated",
        ),
    ],
)
async def test_service_summary_reports_changed_case_fields(
    field: str, before: object, after: object, expected: str
) -> None:
    client = AsyncMock(spec=AllureClient)
    service = TestCaseService(client=client)
    before_case = _case(**{field: before})
    after_case = _case(**{field: after})
    service.get_test_case = AsyncMock(side_effect=[before_case])  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=after_case)  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(10, TestCaseUpdate())

    assert result.changes == [expected]


@pytest.mark.asyncio
async def test_service_summary_omits_unchanged_scenario_custom_fields_and_issues() -> None:
    client = AsyncMock(spec=AllureClient)
    client.get_test_case_scenario.return_value = TestCaseScenarioV2Dto(steps=[])
    service = TestCaseService(client=client)
    case = _case(issues=[SimpleNamespace(name="ABC-1")])
    service.get_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.get_test_case_custom_fields_values = AsyncMock(return_value={"Priority": "P1"})  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(
        10,
        TestCaseUpdate(
            steps=[],
            attachments=[],
            custom_fields={"Priority": "P1"},
            issues=["ABC-1"],
            remove_issues=["MISSING-2"],
            clear_issues=False,
        ),
    )

    assert result.changes == []


@pytest.mark.asyncio
async def test_service_summary_reports_changed_scenario_and_custom_fields() -> None:
    client = AsyncMock(spec=AllureClient)
    client.get_test_case_scenario.side_effect = [
        TestCaseScenarioV2Dto(steps=[]),
        TestCaseScenarioV2Dto(
            steps=[
                SharedStepScenarioDtoStepsInner.model_construct(
                    actual_instance=BodyStepDto.model_construct(body="updated")
                )
            ]
        ),
    ]
    service = TestCaseService(client=client)
    case = _case()
    service.get_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.get_test_case_custom_fields_values = AsyncMock(side_effect=[{"Priority": "P1"}, {"Priority": "P0"}])  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(
        10,
        TestCaseUpdate(steps=[{"action": "updated"}], attachments=[], custom_fields={"Priority": "P0"}),
    )

    assert result.changes == ["steps updated", "custom fields updated"]


@pytest.mark.asyncio
async def test_service_summary_reports_changed_attachments_only() -> None:
    client = AsyncMock(spec=AllureClient)
    client.get_test_case_scenario.side_effect = [
        TestCaseScenarioV2Dto(steps=[]),
        TestCaseScenarioV2Dto(
            steps=[
                SharedStepScenarioDtoStepsInner(
                    actual_instance=AttachmentStepDto(type="AttachmentStepDto", attachment_id=9)
                )
            ]
        ),
    ]
    service = TestCaseService(client=client)
    case = _case()
    service.get_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(
        10,
        TestCaseUpdate(steps=[], attachments=[{"name": "evidence.png", "content": "QQ=="}]),
    )

    assert result.changes == ["attachments updated"]


def test_scenario_signatures_ignore_server_generated_step_ids() -> None:
    before = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner(
                actual_instance=BodyStepDtoWithSteps(type="BodyStepDto", body="same", id=1)
            ),
            SharedStepScenarioDtoStepsInner(
                actual_instance=AttachmentStepDto(type="AttachmentStepDto", attachment_id=9)
            ),
        ]
    )
    after = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner(
                actual_instance=BodyStepDtoWithSteps(type="BodyStepDto", body="same", id=200)
            ),
            SharedStepScenarioDtoStepsInner(
                actual_instance=AttachmentStepDto(type="AttachmentStepDto", attachment_id=9)
            ),
        ]
    )

    assert TestCaseService._scenario_change_signatures(before) == TestCaseService._scenario_change_signatures(after)


def test_scenario_signatures_retain_unparsed_wrapper_values() -> None:
    before = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner.model_construct(
                oneof_schema_2_validator=BodyStepDto(type="BodyStepDto", body="before"), actual_instance=None
            )
        ]
    )
    after = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner.model_construct(
                oneof_schema_2_validator=BodyStepDto(type="BodyStepDto", body="after"), actual_instance=None
            )
        ]
    )

    assert TestCaseService._scenario_change_signatures(before) != TestCaseService._scenario_change_signatures(after)


def test_scenario_signatures_ignore_ids_in_unparsed_wrappers() -> None:
    before = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner.model_construct(
                oneof_schema_2_validator=BodyStepDtoWithSteps(type="BodyStepDto", body="same", id=1),
                actual_instance=None,
            )
        ]
    )
    after = TestCaseScenarioV2Dto(
        steps=[
            SharedStepScenarioDtoStepsInner.model_construct(
                oneof_schema_2_validator=BodyStepDtoWithSteps(type="BodyStepDto", body="same", id=200),
                actual_instance=None,
            )
        ]
    )

    assert TestCaseService._scenario_change_signatures(before) == TestCaseService._scenario_change_signatures(after)


@pytest.mark.asyncio
async def test_service_summary_validates_steps_before_reading_test_case() -> None:
    service = TestCaseService(client=AsyncMock(spec=AllureClient))
    service.get_test_case = AsyncMock()  # type: ignore[method-assign]

    with pytest.raises(AllureValidationError):
        await service.update_test_case_with_changes(10, TestCaseUpdate(steps=[{"action": 123}]))

    service.get_test_case.assert_not_awaited()


@pytest.mark.asyncio
async def test_service_summary_reports_actual_issue_set_changes() -> None:
    client = AsyncMock(spec=AllureClient)
    service = TestCaseService(client=client)
    before = _case(issues=[SimpleNamespace(name="ABC-1")])
    after = _case(issues=[SimpleNamespace(name="ABC-2")])
    service.get_test_case = AsyncMock(return_value=before)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=after)  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(
        10,
        TestCaseUpdate(issues=["ABC-2"], remove_issues=["ABC-1"], clear_issues=True),
    )

    assert result.changes == ["added 1 issues (ABC-2)", "removed 1 issues (ABC-1)"]


@pytest.mark.asyncio
async def test_service_summary_omits_clear_when_issue_set_is_already_empty() -> None:
    client = AsyncMock(spec=AllureClient)
    service = TestCaseService(client=client)
    case = _case(issues=[])
    service.get_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(10, TestCaseUpdate(clear_issues=True))

    assert result.changes == []


@pytest.mark.asyncio
async def test_service_summary_uses_issue_ids_when_names_are_missing() -> None:
    client = AsyncMock(spec=AllureClient)
    service = TestCaseService(client=client)
    before = _case(issues=[SimpleNamespace(id=1, integration_id=7)])
    after = _case(issues=[SimpleNamespace(id=2, integration_id=7)])
    service.get_test_case = AsyncMock(return_value=before)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(return_value=after)  # type: ignore[method-assign]

    result = await service.update_test_case_with_changes(10, TestCaseUpdate(clear_issues=True))

    assert result.changes == ["added 1 issues (id:2)", "removed 1 issues (id:1)"]


@pytest.mark.asyncio
async def test_service_summary_propagates_update_errors() -> None:
    service = TestCaseService(client=AsyncMock(spec=AllureClient))
    case = _case()
    service.get_test_case = AsyncMock(return_value=case)  # type: ignore[method-assign]
    service.update_test_case = AsyncMock(side_effect=RuntimeError("TestOps patch failed"))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="TestOps patch failed"):
        await service.update_test_case_with_changes(10, TestCaseUpdate(precondition="new"))
