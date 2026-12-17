"""GH-512: coverage for get_test_case_details audited fields (expected_result etc.)."""

from types import SimpleNamespace

from src.services.search_service import TestCaseDetails


def _tc(**overrides):
    base = dict(
        id=42,
        name="TC 42",
        description=None,
        precondition=None,
        expected_result=None,
        expectedResult=None,
        automated=None,
        test_layer=None,
        testLayer=None,
        workflow=None,
        links=None,
        issues=None,
        status=SimpleNamespace(name="Draft"),
        automation_status=None,
        tags=[],
        custom_fields=[],
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _details(tc, scenario=None):
    return TestCaseDetails(test_case=tc, scenario=scenario, attachments=(), steps_source="scenario")


class TestExpectedResult:
    def test_serialize_expected_result_present(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(expected_result="All good")
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["expected_result"] == "All good"

    def test_serialize_expected_result_alias(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(expectedResult="Via alias")
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["expected_result"] == "Via alias"

    def test_serialize_expected_result_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["expected_result"] is None

    def test_serialize_expected_result_empty_string_preserved(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(expected_result="")
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["expected_result"] == ""

    def test_serialize_expected_result_alias_empty_string(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(expectedResult="")
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["expected_result"] == ""

    def test_format_expected_result_shown(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(expected_result="Should be green", id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Expected result:**" in text
        assert "Should be green" in text

    def test_format_expected_result_hidden_when_absent(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "Expected result:" not in text

    def test_format_expected_result_empty_string_still_shown(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(expected_result="", id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Expected result:**" in text

    def test_format_expected_result_alias_empty_string(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(expectedResult="", id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Expected result:**" in text

    def test_format_expected_result_alias(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(expectedResult="Alias text", id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "Alias text" in text


class TestAutomated:
    def test_serialize_automated_true(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(automated=True)
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["automated"] is True

    def test_serialize_automated_false(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(automated=False)
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["automated"] is False

    def test_serialize_automated_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["automated"] is None


class TestTestLayer:
    def test_serialize_test_layer(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(test_layer=SimpleNamespace(id=7, name="API"))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["test_layer"] == {"id": 7, "name": "API"}

    def test_serialize_test_layer_alias(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(testLayer=SimpleNamespace(id=8, name="UI"))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["test_layer"] == {"id": 8, "name": "UI"}

    def test_serialize_test_layer_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["test_layer"] is None

    def test_serialize_test_layer_partial(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(test_layer=SimpleNamespace(id=None, name=None))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["test_layer"] is None

    def test_format_test_layer(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(test_layer=SimpleNamespace(id=7, name="API"), id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Test layer:**" in text
        assert "API" in text

    def test_format_test_layer_id_only(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(test_layer=SimpleNamespace(id=7, name=None), id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Test layer:**" in text


class TestWorkflow:
    def test_serialize_workflow(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(workflow=SimpleNamespace(id=3, name="Draft"))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["workflow"] == {"id": 3, "name": "Draft"}

    def test_serialize_workflow_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["workflow"] is None

    def test_serialize_workflow_partial(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(workflow=SimpleNamespace(id=None, name=None))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["workflow"] is None

    def test_format_workflow(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(workflow=SimpleNamespace(id=3, name="Draft"), id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Workflow:**" in text


class TestLinks:
    def test_serialize_links(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(links=[SimpleNamespace(name="Docs", url="https://example.com", type="doc")])
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["links"] == [{"name": "Docs", "url": "https://example.com", "type": "doc"}]

    def test_serialize_links_without_type(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(links=[SimpleNamespace(name="Docs", url="https://example.com", type=None)])
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["links"] == [{"name": "Docs", "url": "https://example.com"}]

    def test_serialize_links_skips_no_url(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(links=[SimpleNamespace(name="Docs", url=None, type=None)])
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["links"] is None

    def test_serialize_links_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["links"] is None

    def test_format_links(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(links=[SimpleNamespace(name="Docs", url="https://example.com", type="doc")], id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Links:**" in text
        assert "https://example.com" in text


class TestIssues:
    def test_serialize_issues(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(
            issues=[
                SimpleNamespace(
                    key="PROJ-123", name="My Issue", url="https://jira.example.com/PROJ-123", type="Bug", id=99
                )
            ]
        )
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["issues"] is not None
        assert payload["issues"][0]["key"] == "PROJ-123"
        assert payload["issues"][0]["url"] == "https://jira.example.com/PROJ-123"

    def test_serialize_issues_none(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc()
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["issues"] is None

    def test_serialize_issues_skip_empty(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(issues=[SimpleNamespace(key=None, name=None, id=None, url=None, type=None)])
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["issues"] is None

    def test_format_issues(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(
            issues=[
                SimpleNamespace(key="PROJ-123", name="My Issue", url="https://jira.example.com/P", type=None, id=1)
            ],
            id=1,
            name="T",
        )
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "**Linked issues:**" in text
        assert "PROJ-123" in text

    def test_format_issues_empty_skipped(self):
        from src.tools.search import _format_test_case_details

        tc = _tc(issues=[], id=1, name="T")
        text = _format_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert "Linked issues:" not in text


class TestOutputSchemas:
    def test_test_case_details_output_accepts_new_fields(self):
        from src.tools.output_schemas import TestCaseDetailsOutput

        m = TestCaseDetailsOutput(
            id=1,
            name="T",
            expected_result="ok",
            automated=True,
            test_layer={"id": 7, "name": "API"},
            workflow={"id": 3, "name": "Draft"},
            links=[{"name": "Docs", "url": "https://example.com"}],
            issues=[{"key": "PROJ-1", "name": "Issue"}],
        )
        assert m.expected_result == "ok"
        assert m.automated is True

    def test_tool_output_model_has_new_fields(self):
        from src.tools.output_schemas import ToolOutputModel

        assert "expected_result" in ToolOutputModel.model_fields
        assert "automated" in ToolOutputModel.model_fields
        assert "test_layer" in ToolOutputModel.model_fields
        assert "workflow" in ToolOutputModel.model_fields
        assert "links" in ToolOutputModel.model_fields


class TestSerializeHelpersEdge:
    def test_serialize_test_layer_name_only(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(test_layer=SimpleNamespace(id=None, name="API"))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["test_layer"] == {"name": "API"}

    def test_serialize_workflow_name_only(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(workflow=SimpleNamespace(id=None, name="Draft"))
        payload = _serialize_test_case_details(_details(tc), base_url="", project_id=0, depth=2)
        assert payload["workflow"] == {"name": "Draft"}

    def test_full_payload_all_fields(self):
        from src.tools.search import _serialize_test_case_details

        tc = _tc(
            expected_result="Done",
            automated=True,
            test_layer=SimpleNamespace(id=1, name="Unit"),
            workflow=SimpleNamespace(id=2, name="W"),
            links=[SimpleNamespace(name="L", url="https://l.example.com", type=None)],
            issues=[SimpleNamespace(key="K-1", name="N", url=None, type=None, id=5)],
        )
        payload = _serialize_test_case_details(
            _details(tc), base_url="https://b.example.com", project_id=1, owner_test_case_id=42, depth=2
        )
        assert payload["expected_result"] == "Done"
        assert payload["automated"] is True
        assert payload["test_layer"] is not None
        assert payload["workflow"] is not None
        assert payload["links"] is not None
        assert payload["issues"] is not None
        assert payload["url"] == "https://b.example.com/project/1/test-cases/42"
