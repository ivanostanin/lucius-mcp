"""Unit tests for cleanup service methods."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError
from src.services.custom_field_service import CustomFieldService
from src.services.shared_step_service import SharedStepService
from src.services.test_case_service import TestCaseService


@pytest.fixture
def mock_client() -> MagicMock:
    client = MagicMock()
    client.get_project.return_value = 1
    return client


@pytest.mark.asyncio
async def test_cleanup_archived_test_cases_force_deletes_archived_and_deleted(mock_client: MagicMock) -> None:
    service = TestCaseService(client=mock_client)
    mock_client.list_deleted_test_cases = AsyncMock(
        side_effect=[
            SimpleNamespace(
                content=[
                    SimpleNamespace(id=101, status=SimpleNamespace(name="Archived")),
                    SimpleNamespace(id=102, status=SimpleNamespace(name="Deleted")),
                ]
            ),
            SimpleNamespace(content=[]),
        ]
    )
    mock_client.delete_test_case = AsyncMock()

    deleted_count = await service.cleanup_archived(page_size=2)

    assert deleted_count == 2
    assert mock_client.delete_test_case.await_args_list == [
        call(101, force=True),
        call(102, force=True),
    ]


@pytest.mark.asyncio
async def test_cleanup_archived_test_cases_accepts_missing_status(mock_client: MagicMock) -> None:
    service = TestCaseService(client=mock_client)
    mock_client.list_deleted_test_cases = AsyncMock(
        side_effect=[
            SimpleNamespace(content=[SimpleNamespace(id=999, status=None)]),
            SimpleNamespace(content=[]),
        ]
    )
    mock_client.delete_test_case = AsyncMock()

    deleted_count = await service.cleanup_archived(page_size=100)

    assert deleted_count == 1
    mock_client.delete_test_case.assert_awaited_once_with(999, force=True)


@pytest.mark.asyncio
async def test_list_archived_test_cases_rejects_boolean_ids(mock_client: MagicMock) -> None:
    service = TestCaseService(client=mock_client)
    mock_client.list_deleted_test_cases = AsyncMock()

    with pytest.raises(AllureValidationError, match="positive integers"):
        await service.list_archived_ids(test_case_ids=[True])

    mock_client.list_deleted_test_cases.assert_not_awaited()


@pytest.mark.asyncio
async def test_cleanup_archived_shared_steps_hard_deletes_archived_only(mock_client: MagicMock) -> None:
    service = SharedStepService(client=mock_client)
    mock_client.list_shared_steps = AsyncMock(
        side_effect=[
            SimpleNamespace(
                content=[
                    SimpleNamespace(id=11, archived=True),
                    SimpleNamespace(id=12, archived=False),
                    SimpleNamespace(id=13, archived=True),
                ]
            ),
            SimpleNamespace(content=[]),
        ]
    )
    mock_client.purge_shared_step = AsyncMock(side_effect=[None, AllureNotFoundError("not found")])

    deleted_count = await service.cleanup_archived(page_size=100)

    assert deleted_count == 1
    assert mock_client.purge_shared_step.await_args_list == [call(11), call(13)]


@pytest.mark.asyncio
async def test_list_archived_shared_steps_rejects_boolean_ids(mock_client: MagicMock) -> None:
    service = SharedStepService(client=mock_client)
    mock_client.list_shared_steps = AsyncMock()

    with pytest.raises(AllureValidationError, match="positive integers"):
        await service.list_archived_ids(shared_step_ids=[True])

    mock_client.list_shared_steps.assert_not_awaited()


@pytest.mark.asyncio
async def test_cleanup_unused_custom_fields_removes_only_unused(mock_client: MagicMock) -> None:
    service = CustomFieldService(client=mock_client)
    mock_client.list_project_custom_fields = AsyncMock(
        side_effect=[
            [
                SimpleNamespace(custom_field=SimpleNamespace(id=201)),
                SimpleNamespace(custom_field=SimpleNamespace(id=202)),
                SimpleNamespace(custom_field=SimpleNamespace(id=202)),
            ],
            [],
        ]
    )
    mock_client.count_test_cases_in_projects = AsyncMock(
        side_effect=[
            [SimpleNamespace(id=1, test_case_count=3)],
            [SimpleNamespace(id=1, test_case_count=0)],
            [SimpleNamespace(id=1, test_case_count=0)],
        ]
    )
    mock_client.remove_custom_field_from_project = AsyncMock()

    deleted_count = await service.cleanup_unused(page_size=100)

    assert deleted_count == 1
    assert mock_client.count_test_cases_in_projects.await_args_list == [
        call(project_ids=[1], custom_field_id=201, deleted=False),
        call(project_ids=[1], custom_field_id=202, deleted=False),
        call(project_ids=[1], custom_field_id=202, deleted=True),
    ]
    mock_client.remove_custom_field_from_project.assert_awaited_once_with(custom_field_id=202, project_id=1)


@pytest.mark.asyncio
async def test_cleanup_unused_custom_fields_continues_when_remove_fails(mock_client: MagicMock) -> None:
    service = CustomFieldService(client=mock_client)
    mock_client.list_project_custom_fields = AsyncMock(
        side_effect=[
            [
                SimpleNamespace(custom_field=SimpleNamespace(id=301)),
                SimpleNamespace(custom_field=SimpleNamespace(id=302)),
            ],
            [],
        ]
    )
    mock_client.count_test_cases_in_projects = AsyncMock(
        side_effect=[
            [SimpleNamespace(id=1, test_case_count=0)],
            [SimpleNamespace(id=1, test_case_count=0)],
            [SimpleNamespace(id=1, test_case_count=0)],
            [SimpleNamespace(id=1, test_case_count=0)],
        ]
    )
    mock_client.remove_custom_field_from_project = AsyncMock(side_effect=[AllureAPIError("blocked"), None])

    deleted_count = await service.cleanup_unused(page_size=100)

    assert deleted_count == 1
    assert mock_client.remove_custom_field_from_project.await_args_list == [
        call(custom_field_id=301, project_id=1),
        call(custom_field_id=302, project_id=1),
    ]
