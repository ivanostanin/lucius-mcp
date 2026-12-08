import re
from dataclasses import dataclass, field
from typing import Literal

from src.client import AllureClient, PageTestCaseDto, TestCaseDto, TestCaseScenarioV2Dto
from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError, TestCaseNotFoundError
from src.utils.aql import normalize_aql
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class TestCaseListResult:
    """Result of listing test cases."""

    items: list[TestCaseDto]
    total: int
    page: int
    size: int
    total_pages: int


@dataclass
class TestCaseDetails:
    """Full test case details including scenario."""

    test_case: TestCaseDto
    scenario: TestCaseScenarioV2Dto | None
    attachments: tuple[object, ...] = field(default_factory=tuple)
    # "last_result": the test case has no scenario of its own and the steps are those of its latest result.
    steps_source: Literal["scenario", "last_result"] = "scenario"


@dataclass
class ParsedQuery:
    """Parsed search query components."""

    name_query: str | None
    tags: list[str]


class SearchQueryParser:
    """Parses search queries into structured components."""

    TAG_PATTERN = re.compile(r"tag:(\S+)", re.IGNORECASE)

    @classmethod
    def parse(cls, query: str) -> ParsedQuery:
        """Parse a search query into name and tag components.

        Args:
            query: Raw search query string.

        Returns:
            ParsedQuery with separated name and tag filters.

        Examples:
            >>> SearchQueryParser.parse("login flow")
            ParsedQuery(name_query="login flow", tags=[])

            >>> SearchQueryParser.parse("tag:smoke tag:auth")
            ParsedQuery(name_query=None, tags=["smoke", "auth"])

            >>> SearchQueryParser.parse("login tag:auth")
            ParsedQuery(name_query="login", tags=["auth"])
        """
        tags = cls.TAG_PATTERN.findall(query)
        name_query = cls.TAG_PATTERN.sub("", query).strip()

        return ParsedQuery(
            name_query=name_query if name_query else None,
            tags=tags,
        )


class SearchService:
    """Service for search and discovery operations."""

    def __init__(
        self,
        client: AllureClient,
    ) -> None:
        self._client = client
        self._project_id = client.get_project()

    async def get_test_case_details(self, test_case_id: int) -> TestCaseDetails:
        """Retrieve a single test case with full details."""

        if not isinstance(test_case_id, int) or test_case_id <= 0:
            raise AllureValidationError("Test case ID must be a positive integer")

        try:
            test_case = await self._client.get_test_case(test_case_id)
            scenario = await self._client.get_test_case_scenario(test_case_id)
            steps_source: Literal["scenario", "last_result"] = "scenario"
            if not getattr(scenario, "steps", None):
                last_result_scenario = await self._get_scenario_from_last_result(test_case_id)
                if last_result_scenario is not None:
                    scenario, steps_source = last_result_scenario, "last_result"
            attachments = await self._list_test_case_attachments(test_case_id)
            return TestCaseDetails(
                test_case=test_case, scenario=scenario, attachments=attachments, steps_source=steps_source
            )
        except TestCaseNotFoundError:
            raise
        except AllureNotFoundError as e:
            raise TestCaseNotFoundError(
                test_case_id=test_case_id,
                status_code=e.status_code,
                response_body=e.response_body,
            ) from e

    async def _get_scenario_from_last_result(self, test_case_id: int) -> TestCaseScenarioV2Dto | None:
        """Steps of the latest result, for a test case created from autotest results.

        TestOps keeps no scenario on such a test case; its steps are on its results.
        Best effort: a test case without a result, or an error here, leaves the details without steps.
        """

        try:
            scenario = await self._client.get_test_case_scenario_from_last_result(test_case_id)
        except AllureNotFoundError:
            return None
        except AllureAPIError:
            logger.warning("Could not read the steps of the latest result of test case %s", test_case_id, exc_info=True)
            return None
        return scenario if scenario.steps else None

    async def _list_test_case_attachments(self, test_case_id: int) -> tuple[object, ...]:
        """Collect the metadata rows that back attachment scenario steps."""

        attachments: list[object] = []
        for page in range(100):
            result = await self._client.list_test_case_attachments(test_case_id, page=page, size=100)
            content = getattr(result, "content", None)
            if isinstance(content, list):
                attachments.extend(content)
            if getattr(result, "last", True) is not False:
                return tuple(attachments)

        raise AllureValidationError("Test case attachment pagination exceeded 100 pages")

    async def list_test_cases(
        self,
        page: int = 0,
        size: int = 20,
        name_filter: str | None = None,
        tags: list[str] | None = None,
        status: str | None = None,
    ) -> TestCaseListResult:
        """List test cases in a project with pagination.

        Args:
            page: Zero-based page index.
            size: Page size.
            name_filter: Optional search query for test case name.
            tags: Optional list of tags to filter.
            status: Optional test case status filter.

        Returns:
            TestCaseListResult with items and pagination metadata.
        """
        self._validate_project_id(self._project_id)
        self._validate_pagination(page, size)

        response = await self._client.list_test_cases(
            project_id=self._project_id,
            page=page,
            size=size,
            search=name_filter,
            tags=tags,
            status=status,
        )

        return self._build_result(response)

    async def search_test_cases(
        self,
        query: str | None = None,
        page: int = 0,
        size: int = 20,
        *,
        aql: str | None = None,
    ) -> TestCaseListResult:
        """Search test cases by name/tag query or raw AQL.

        When `aql` is provided, bypasses the simple query parser and passes
        the raw AQL directly to the Allure search endpoint. This supports
        complex queries with AND, OR, NOT operators and field-specific filters.

        Args:
            query: Simple search query with optional tag: filters (ignored if aql is set).
            page: Zero-based page index.
            size: Page size (max 100).
            aql: Optional raw AQL query. Examples:
                - 'status="failed" and tag="regression"'
                - '(createdBy = "John" or createdBy = "Jane") and name ~= "test"'
                - 'tag in ["smoke", "e2e"] and not automated = true'

        Returns:
            TestCaseListResult with items and pagination metadata.

        Raises:
            AllureValidationError: If query/AQL is empty or AQL syntax is invalid.
        """
        self._validate_project_id(self._project_id)
        self._validate_pagination(page, size)

        # AQL mode: pass raw query to Allure
        if aql is not None:
            if not isinstance(aql, str) or not aql.strip():
                raise AllureValidationError("AQL query must be a non-empty string")
            normalized_aql = normalize_aql(aql)

            # Optionally validate AQL syntax before executing
            is_valid, _count = await self._client.validate_test_case_query(
                project_id=self._project_id,
                rql=normalized_aql,
            )
            if not is_valid:
                raise AllureValidationError(
                    f"Invalid AQL syntax: '{aql}'. "
                    "Use operators: and, or, not. Strings must be double-quoted. "
                    'Example: \'status = "failed" and tag = "regression"\''
                )

            response = await self._client.search_test_cases_aql(
                project_id=self._project_id,
                rql=normalized_aql,
                page=page,
                size=size,
            )
            return self._build_result(response)

        # Simple query mode: parse and translate to internal search
        if not isinstance(query, str) or not query.strip():
            raise AllureValidationError("Search query must be a non-empty string")

        parsed = SearchQueryParser.parse(query)
        if not parsed.name_query and not parsed.tags:
            raise AllureValidationError("Search query must include a name or tag filter")

        response = await self._client.list_test_cases(
            project_id=self._project_id,
            page=page,
            size=size,
            search=parsed.name_query,
            tags=parsed.tags or None,
            status=None,
        )

        return self._build_result(response)

    def _build_result(self, response: PageTestCaseDto) -> TestCaseListResult:
        items = response.content or []
        return TestCaseListResult(
            items=items,
            total=response.total_elements or 0,
            page=response.number or 0,
            size=response.size or 0,
            total_pages=response.total_pages or 0,
        )

    def _validate_project_id(self, project_id: int) -> None:
        if not isinstance(project_id, int):
            raise AllureValidationError(f"Project ID must be an integer, got {type(project_id).__name__}")
        if project_id <= 0:
            raise AllureValidationError("Project ID is required and must be positive")

    def _validate_pagination(self, page: int, size: int) -> None:
        if not isinstance(page, int) or page < 0:
            raise AllureValidationError("Page must be a non-negative integer")
        if not isinstance(size, int) or size <= 0:
            raise AllureValidationError("Size must be a positive integer")
        if size > 100:
            raise AllureValidationError("Size must be 100 or less")
