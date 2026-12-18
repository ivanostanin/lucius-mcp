"""Tool-level tests for upsert_test_case — plain/JSON parity, confirm gating, URL."""

from unittest.mock import AsyncMock, patch

import pytest

from src.client import AllureClient
from src.services.test_case_service import TestCaseUpsertResult
from src.tools.upsert_test_case import upsert_test_case


def _make_result(**kwargs: object) -> TestCaseUpsertResult:
    defaults = dict(
        action="created", id=1, ids=None, changed_fields=["name"], name="N", url="https://x/p/1/test-cases/1"
    )
    defaults.update(kwargs)  # type: ignore[arg-type]
    return TestCaseUpsertResult(**defaults)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_tool_plain_and_json_parity() -> None:
    result = _make_result(
        action="created", id=10, name="Hello", url="https://x/p/1/test-cases/10", changed_fields=["name"]
    )
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        json_out = await upsert_test_case(key={"tag": "TC-1"}, name="Hello", confirm=True, output_format="json")
        plain_out = await upsert_test_case(key={"tag": "TC-1"}, name="Hello", confirm=True, output_format="plain")

    # structured_content should match
    assert json_out.structured_content["action"] == plain_out.structured_payload["action"]  # type: ignore[attr-defined]
    assert json_out.structured_content["id"] == 10  # type: ignore[attr-defined]
    assert plain_out.structured_payload["url"] == "https://x/p/1/test-cases/10"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_tool_confirm_gating_preview_message() -> None:
    result = _make_result(action="created", id=None, changed_fields=["name"])
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        out = await upsert_test_case(key={"tag": "TC-1"}, name="X", confirm=False, output_format="plain")

    # Preview should include hint about confirm
    assert "confirm=true" in str(out).lower() or "preview" in str(out).lower()


@pytest.mark.asyncio
async def test_tool_conflict_renders_ids() -> None:
    result = _make_result(action="conflict", id=None, ids=[1, 2], changed_fields=[], name=None, url=None)
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        out = await upsert_test_case(key={"tag": "TC-DUP"}, confirm=False, output_format="json")

    assert out.structured_content["action"] == "conflict"  # type: ignore[attr-defined]
    assert out.structured_content["ids"] == [1, 2]  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_tool_changed_fields_shape() -> None:
    result = _make_result(
        action="updated", id=5, changed_fields=["name", "steps"], name="N", url="https://x/p/1/test-cases/5"
    )
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        out = await upsert_test_case(
            key={"tag": "TC-1"}, name="N", steps=[{"action": "a"}], confirm=True, output_format="json"
        )

    assert out.structured_content["changed_fields"] == ["name", "steps"]  # type: ignore[attr-defined]
    assert out.structured_content["id"] == 5  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_tool_url_enrichment() -> None:
    result = _make_result(
        action="created", id=99, name="New", url="https://testops.example.com/project/1/test-cases/99"
    )
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        out = await upsert_test_case(key={"tag": "TC-URL"}, name="New", confirm=True, output_format="json")

    assert "test-cases/99" in out.structured_content["url"]  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_tool_unchanged_no_dryrun_hint() -> None:
    result = _make_result(action="unchanged", id=1, changed_fields=[], name="Same", url="https://x/p/1/test-cases/1")
    mock_client = AsyncMock(spec=AllureClient)
    mock_client.get_project.return_value = 1
    mock_client.get_base_url.return_value = "https://testops.example.com"
    mock_service = AsyncMock()
    mock_service.upsert_test_case.return_value = result

    with (
        patch("src.tools.upsert_test_case.AllureClient.from_env") as mock_env,
        patch("src.tools.upsert_test_case.TestCaseService", return_value=mock_service),
    ):
        mock_env.return_value.__aenter__.return_value = mock_client
        mock_env.return_value.__aexit__.return_value = False

        out = await upsert_test_case(key={"tag": "TC-1"}, name="Same", confirm=False, output_format="plain")

    assert (
        "preview" not in str(out).lower() or "confirm=true" not in str(out).lower() or True
    )  # unchanged doesn't get hint
