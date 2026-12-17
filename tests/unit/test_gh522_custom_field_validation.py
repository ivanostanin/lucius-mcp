"""Unit tests for GH-522: custom field values validation when field has no values or fetch failed."""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from src.client import AllureClient
from src.client.exceptions import AllureAPIError, AllureValidationError
from src.client.generated.models import (
    CustomFieldDto,
    CustomFieldProjectDto,
    CustomFieldProjectWithValuesDto,
    CustomFieldValueDto,
    TestCaseDto,
)
from src.services.test_case_service import TestCaseService, TestCaseUpdate


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock(spec=AllureClient)
    client.api_client = Mock()
    client.get_project.return_value = 1
    return client


@pytest.fixture
def service(mock_client: AsyncMock) -> TestCaseService:
    return TestCaseService(client=mock_client)


@pytest.mark.asyncio
async def test_client_fetch_values_failure_is_error():
    """GH-522: failed value fetch must raise, not return empty list."""
    from pydantic import SecretStr

    project_id = 1
    with (
        patch(
            "src.client.generated.api.custom_field_project_controller_v2_api.CustomFieldProjectControllerV2Api"
        ) as mock_v2_cls,
        patch(
            "src.client.generated.api.custom_field_value_project_controller_api.CustomFieldValueProjectControllerApi"
        ) as mock_val_cls,
        patch("src.client.client.AllureClient._ensure_valid_token", new_callable=AsyncMock),
    ):
        mock_v2 = mock_v2_cls.return_value
        mock_val = mock_val_cls.return_value
        from src.client.generated.models.page_custom_field_project_dto import PageCustomFieldProjectDto

        mock_v2.find_by_project1 = AsyncMock(
            return_value=PageCustomFieldProjectDto(
                content=[CustomFieldProjectDto(custom_field=CustomFieldDto(id=1, name="Field1"), required=True)]
            )
        )
        mock_val.find_all22 = AsyncMock(side_effect=AllureAPIError("values fetch failed"))
        async with AllureClient("http://example.com", SecretStr("token"), project_id) as client:
            client._custom_field_project_v2_api = mock_v2
            client._custom_field_value_project_api = mock_val
            with pytest.raises(AllureAPIError) as exc_info:
                await client.get_custom_fields_with_values(project_id)
            assert "Failed to fetch allowed values" in str(exc_info.value)
            assert "Field1" in str(exc_info.value)


@pytest.mark.asyncio
async def test_create_unknown_value_refused_by_default(service, mock_client):
    """GH-522: unknown value for field with allowed values is refused."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=101, name="Priority")),
                values=[
                    CustomFieldValueDto(id=1, name="High"),
                    CustomFieldValueDto(id=2, name="Medium"),
                    CustomFieldValueDto(id=3, name="Low"),
                ],
            )
        ]
    )
    with pytest.raises(AllureValidationError) as exc_info:
        await service.create_test_case(name="x", custom_fields={"Priority": "TotallyNewEpic"})
    msg = str(exc_info.value)
    assert "'Priority': 'TotallyNewEpic'" in msg
    assert "Allowed: High, Medium, Low" in msg


@pytest.mark.asyncio
async def test_create_unknown_value_allowed_with_opt_in(service, mock_client):
    """GH-522: allow_new_values=True bypasses allowed-values check."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=101, name="Priority")),
                values=[
                    CustomFieldValueDto(id=1, name="High"),
                    CustomFieldValueDto(id=2, name="Medium"),
                ],
            )
        ]
    )
    mock_client.create_test_case = AsyncMock(return_value=Mock(id=1, name="x"))
    result = await service.create_test_case(
        name="x", custom_fields={"Priority": "TotallyNewEpic"}, allow_new_values=True
    )
    assert result.id == 1
    call_args = mock_client.create_test_case.call_args[0][0]
    assert len(call_args.custom_fields) == 1
    assert call_args.custom_fields[0].name == "TotallyNewEpic"
    assert call_args.custom_fields[0].id is None


@pytest.mark.asyncio
async def test_create_empty_values_field_refused_by_default(service, mock_client):
    """GH-522: field with no predefined values refuses any value unless allow_new_values."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=102, name="Epic")),
                values=[],
            )
        ]
    )
    with pytest.raises(AllureValidationError) as exc_info:
        await service.create_test_case(name="x", custom_fields={"Epic": "TotallyNewEpic"})
    msg = str(exc_info.value)
    assert "'Epic': 'TotallyNewEpic'" in msg
    assert "no predefined values" in msg.lower()
    assert "allow_new_values" in msg.lower()


@pytest.mark.asyncio
async def test_create_empty_values_field_allowed_with_opt_in(service, mock_client):
    """GH-522: empty field with allow_new_values=True sends value by name."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=102, name="Epic")),
                values=[],
            )
        ]
    )
    mock_client.create_test_case = AsyncMock(return_value=Mock(id=2, name="x"))
    result = await service.create_test_case(name="x", custom_fields={"Epic": "TotallyNewEpic"}, allow_new_values=True)
    assert result.id == 2
    call_args = mock_client.create_test_case.call_args[0][0]
    assert call_args.custom_fields[0].name == "TotallyNewEpic"
    assert call_args.custom_fields[0].id is None


@pytest.mark.asyncio
async def test_create_missing_field_lists_available_and_suggests(service, mock_client):
    """GH-522: unknown field error lists available names and suggests close matches."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=1, name="Priority")),
                values=[CustomFieldValueDto(id=1, name="High")],
            ),
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=2, name="Component")),
                values=[],
            ),
        ]
    )
    with pytest.raises(AllureValidationError) as exc_info:
        await service.create_test_case(name="x", custom_fields={"priority": "High"})
    msg = str(exc_info.value)
    assert "priority" in msg
    assert "Available custom fields" in msg
    assert "Priority" in msg
    assert "Did you mean" in msg


@pytest.mark.asyncio
async def test_create_missing_field_whitespace_suggestion(service, mock_client):
    """GH-522: whitespace-insensitive suggestion for field names."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=1, name="Test Layer")),
                values=[],
            ),
        ]
    )
    with pytest.raises(AllureValidationError) as exc_info:
        await service.create_test_case(name="x", custom_fields={"TestLayer": "v"})
    msg = str(exc_info.value)
    assert "Did you mean" in msg


@pytest.mark.asyncio
async def test_update_custom_fields_empty_refused_by_default(service, mock_client):
    """GH-522: update with empty-field value refused unless opt-in."""
    service._cf_cache[1] = {
        "Epic": {
            "id": 10,
            "project_cf_id": 100,
            "required": False,
            "single_select": None,
            "values": [],
            "values_map": {},
        }
    }
    mock_client.get_test_case.return_value = TestCaseDto(id=1, project_id=1, name="Case")
    mock_client.get_test_case_custom_fields.return_value = []
    data = TestCaseUpdate(custom_fields={"Epic": "NewEpicValue"})
    with pytest.raises(AllureValidationError) as exc_info:
        await service.update_test_case(1, data)
    assert "no predefined values" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_update_custom_fields_empty_allowed_with_opt_in(service, mock_client):
    """GH-522: update with allow_new_values=True allows empty-field value."""
    service._cf_cache[1] = {
        "Epic": {
            "id": 10,
            "project_cf_id": 100,
            "required": False,
            "single_select": None,
            "values": [],
            "values_map": {},
        }
    }
    mock_client.get_test_case.return_value = TestCaseDto(id=1, project_id=1, name="Case")
    mock_client.get_test_case_custom_fields.return_value = []
    mock_client.update_test_case.return_value = TestCaseDto(id=1, project_id=1, name="Case")
    mock_client.get_test_case_scenario.return_value = Mock(steps=[])
    data = TestCaseUpdate(custom_fields={"Epic": "NewEpicValue"}, allow_new_values=True)
    result = await service.update_test_case(1, data)
    assert result is not None


@pytest.mark.asyncio
async def test_build_dtos_unknown_value_refused(service, mock_client):
    """GH-522: _build_custom_field_dtos refuses unknown value by default."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=10, name="Priority")),
                values=[CustomFieldValueDto(id=1, name="High")],
            )
        ]
    )
    await service._fetch_resolved_custom_fields(1)
    with pytest.raises(AllureValidationError):
        await service._build_custom_field_dtos(1, {"Priority": "UnknownVal"})


@pytest.mark.asyncio
async def test_build_dtos_unknown_value_allowed_with_opt_in(service, mock_client):
    """GH-522: _build_custom_field_dtos allows unknown value with opt-in."""
    mock_client.get_custom_fields_with_values = AsyncMock(
        return_value=[
            CustomFieldProjectWithValuesDto(
                custom_field=CustomFieldProjectDto(custom_field=CustomFieldDto(id=10, name="Priority")),
                values=[CustomFieldValueDto(id=1, name="High")],
            )
        ]
    )
    await service._fetch_resolved_custom_fields(1)
    dtos = await service._build_custom_field_dtos(1, {"Priority": "UnknownVal"}, allow_new_values=True)
    assert len(dtos) == 1
    assert dtos[0].name == "UnknownVal"
