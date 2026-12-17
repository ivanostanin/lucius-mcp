"""Integration tests for custom field pagination fix (GH-521).

Verifies that get_custom_fields_with_values pages through ALL pages
of both endpoints (find_by_project1 and find_all22).
"""

from unittest.mock import AsyncMock, patch

import pytest

from src.client import AllureClient
from src.client.generated.models.custom_field_dto import CustomFieldDto
from src.client.generated.models.custom_field_project_dto import CustomFieldProjectDto
from src.client.generated.models.custom_field_value_with_tc_count_dto import CustomFieldValueWithTcCountDto
from src.client.generated.models.page_custom_field_project_dto import PageCustomFieldProjectDto
from src.client.generated.models.page_custom_field_value_with_tc_count_dto import (
    PageCustomFieldValueWithTcCountDto,
)


@pytest.mark.asyncio
async def test_pagination_custom_fields_multi_page() -> None:
    """GH-521: All pages of custom fields must be fetched."""
    project_id = 123

    with (
        patch(
            "src.client.generated.api.custom_field_project_controller_v2_api.CustomFieldProjectControllerV2Api"
        ) as mock_v2_cls,
        patch(
            "src.client.generated.api.custom_field_value_project_controller_api.CustomFieldValueProjectControllerApi"
        ) as mock_val_cls,
    ):
        mock_v2 = mock_v2_cls.return_value
        mock_val = mock_val_cls.return_value

        page0 = PageCustomFieldProjectDto(
            content=[
                CustomFieldProjectDto(custom_field=CustomFieldDto(id=1, name="Field1"), required=True),
                CustomFieldProjectDto(custom_field=CustomFieldDto(id=2, name="Field2"), required=False),
            ],
            last=False,
            total_pages=2,
            number=0,
        )
        page1 = PageCustomFieldProjectDto(
            content=[
                CustomFieldProjectDto(custom_field=CustomFieldDto(id=3, name="Field3"), required=False),
            ],
            last=True,
            total_pages=2,
            number=1,
        )

        mock_v2.find_by_project1 = AsyncMock(side_effect=[page0, page1])  # type: ignore[method-assign]
        mock_val.find_all22 = AsyncMock(
            return_value=PageCustomFieldValueWithTcCountDto(
                content=[CustomFieldValueWithTcCountDto(id=10, name="Val1")],
                last=True,
            )
        )

        with patch("src.client.client.AllureClient._ensure_valid_token", new_callable=AsyncMock):
            from pydantic import SecretStr

            async with AllureClient("http://localhost", SecretStr("token"), project_id) as client:
                client._custom_field_project_v2_api = mock_v2  # type: ignore[attr-defined]
                client._custom_field_value_project_api = mock_val  # type: ignore[attr-defined]

                results = await client.get_custom_fields_with_values(project_id)

                assert len(results) == 3, f"Expected 3 fields from 2 pages, got {len(results)}"
                assert mock_v2.find_by_project1.call_count == 2  # type: ignore[attr-defined]
                first_call = mock_v2.find_by_project1.call_args_list[0]  # type: ignore[attr-defined]
                assert first_call.kwargs["page"] == 0
                assert first_call.kwargs["size"] == 100
                second_call = mock_v2.find_by_project1.call_args_list[1]  # type: ignore[attr-defined]
                assert second_call.kwargs["page"] == 1


@pytest.mark.asyncio
async def test_pagination_custom_field_values_multi_page() -> None:
    """GH-521: All pages of custom field VALUES must be fetched."""
    project_id = 123

    with (
        patch(
            "src.client.generated.api.custom_field_project_controller_v2_api.CustomFieldProjectControllerV2Api"
        ) as mock_v2_cls,
        patch(
            "src.client.generated.api.custom_field_value_project_controller_api.CustomFieldValueProjectControllerApi"
        ) as mock_val_cls,
    ):
        mock_v2 = mock_v2_cls.return_value
        mock_val = mock_val_cls.return_value

        mock_v2.find_by_project1 = AsyncMock(
            return_value=PageCustomFieldProjectDto(
                content=[
                    CustomFieldProjectDto(custom_field=CustomFieldDto(id=99, name="BigField"), required=False),
                ],
                last=True,
                total_pages=1,
            )
        )

        val_page0 = PageCustomFieldValueWithTcCountDto(
            content=[CustomFieldValueWithTcCountDto(id=i, name=f"Val{i}") for i in range(10)],
            last=False,
            total_pages=3,
            number=0,
        )
        val_page1 = PageCustomFieldValueWithTcCountDto(
            content=[CustomFieldValueWithTcCountDto(id=i, name=f"Val{i}") for i in range(10, 20)],
            last=False,
            total_pages=3,
            number=1,
        )
        val_page2 = PageCustomFieldValueWithTcCountDto(
            content=[CustomFieldValueWithTcCountDto(id=i, name=f"Val{i}") for i in range(20, 25)],
            last=True,
            total_pages=3,
            number=2,
        )

        mock_val.find_all22 = AsyncMock(side_effect=[val_page0, val_page1, val_page2])  # type: ignore[method-assign]

        with patch("src.client.client.AllureClient._ensure_valid_token", new_callable=AsyncMock):
            from pydantic import SecretStr

            async with AllureClient("http://localhost", SecretStr("token"), project_id) as client:
                client._custom_field_project_v2_api = mock_v2  # type: ignore[attr-defined]
                client._custom_field_value_project_api = mock_val  # type: ignore[attr-defined]

                results = await client.get_custom_fields_with_values(project_id)

                assert len(results) == 1
                assert len(results[0].values) == 25, f"Expected 25 values, got {len(results[0].values)}"
                assert mock_val.find_all22.call_count == 3  # type: ignore[attr-defined]
                value_names = [v.name for v in results[0].values]
                assert "Val0" in value_names
                assert "Val15" in value_names
                assert "Val24" in value_names


@pytest.mark.asyncio
async def test_pagination_empty_fields_returns_empty() -> None:
    """Edge: project with no custom fields returns empty list."""
    project_id = 123

    with (
        patch(
            "src.client.generated.api.custom_field_project_controller_v2_api.CustomFieldProjectControllerV2Api"
        ) as mock_v2_cls,
        patch(
            "src.client.generated.api.custom_field_value_project_controller_api.CustomFieldValueProjectControllerApi"
        ) as mock_val_cls,
    ):
        mock_v2 = mock_v2_cls.return_value
        mock_val = mock_val_cls.return_value

        mock_v2.find_by_project1 = AsyncMock(
            return_value=PageCustomFieldProjectDto(content=[], last=True, total_pages=0)
        )

        with patch("src.client.client.AllureClient._ensure_valid_token", new_callable=AsyncMock):
            from pydantic import SecretStr

            async with AllureClient("http://localhost", SecretStr("token"), project_id) as client:
                client._custom_field_project_v2_api = mock_v2  # type: ignore[attr-defined]
                client._custom_field_value_project_api = mock_val  # type: ignore[attr-defined]

                results = await client.get_custom_fields_with_values(project_id)

                assert results == []
                mock_val.find_all22.assert_not_called()  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_pagination_field_with_no_values() -> None:
    """Edge: field with no allowed values is still returned with empty values."""
    project_id = 123

    with (
        patch(
            "src.client.generated.api.custom_field_project_controller_v2_api.CustomFieldProjectControllerV2Api"
        ) as mock_v2_cls,
        patch(
            "src.client.generated.api.custom_field_value_project_controller_api.CustomFieldValueProjectControllerApi"
        ) as mock_val_cls,
    ):
        mock_v2 = mock_v2_cls.return_value
        mock_val = mock_val_cls.return_value

        mock_v2.find_by_project1 = AsyncMock(
            return_value=PageCustomFieldProjectDto(
                content=[
                    CustomFieldProjectDto(custom_field=CustomFieldDto(id=5, name="FreeText"), required=False),
                ],
                last=True,
            )
        )
        mock_val.find_all22 = AsyncMock(return_value=PageCustomFieldValueWithTcCountDto(content=[], last=True))

        with patch("src.client.client.AllureClient._ensure_valid_token", new_callable=AsyncMock):
            from pydantic import SecretStr

            async with AllureClient("http://localhost", SecretStr("token"), project_id) as client:
                client._custom_field_project_v2_api = mock_v2  # type: ignore[attr-defined]
                client._custom_field_value_project_api = mock_val  # type: ignore[attr-defined]

                results = await client.get_custom_fields_with_values(project_id)

                assert len(results) == 1
                assert results[0].values == []
