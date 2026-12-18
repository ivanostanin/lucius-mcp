import asyncio
import re
from dataclasses import dataclass, field
from typing import Literal

from src.client import AllureClient, PageTestCaseDto, TestCaseDto, TestCaseScenarioV2Dto
from src.client.exceptions import AllureAPIError, AllureNotFoundError, AllureValidationError, TestCaseNotFoundError
from src.utils.aql import normalize_aql
from src.utils.logger import get_logger

logger = get_logger(__name__)

# Dedicated constants for bulk read (do not reuse launch upload constants).
MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE = 100
MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY = 5

DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS: list[str] = [
    "name",
    "tags",
    "precondition",
    "expected_result",
    "steps",
    "custom_fields",
]

ALLOWED_BULK_TEST_CASE_DETAILS_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "name",
        "status",
        "description",
        "precondition",
        "expected_result",
        "automated",
        "test_layer",
        "workflow",
        "links",
        "issues",
        "tags",
        "custom_fields",
        "attachments",
        "steps",
        "steps_source",
        "url",
    }
)


@dataclass
class BulkItemError:
    """Per-item error for bulk fetch."""

    test_case_id: int
    code: str
    message: str
    index: int = 0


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
class BulkTestCaseDetailsResult:
    """Structured result for bulk test case details."""

    total: int
    succeeded: int
    failed: int
    items: list[TestCaseDetails]
    errors: list[BulkItemError]
    # Effective projection used.
    fields: list[str]
    depth: int | None = 2
    # Pagination when AQL selector was used.
    page: int | None = None
    size: int | None = None
    total_pages: int | None = None
    search_total: int | None = None
    query: str | None = None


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

    async def get_bulk_test_case_details(  # noqa: C901
        self,
        test_case_ids: list[int] | None = None,
        aql: str | None = None,
        query: str | None = None,
        page: int = 0,
        size: int = 20,
        fields: list[str] | None = None,
        depth: int = 2,
    ) -> BulkTestCaseDetailsResult:
        """Bulk fetch of full test case details via concurrent semaphore-bounded reads.

        Exactly one selector must be supplied: either `test_case_ids` or the AQL selector
        (`aql`/`query` + `page`/`size`). Returns per-item successes and errors.

        Projection: `fields` defaults to the minimal diff set when omitted. Unknown fields
        are rejected locally. `depth` applies only when `steps` is in the effective fields.
        """
        # ---- Exactly-one selector validation (before any upstream call) ----
        has_ids = test_case_ids is not None
        has_aql = aql is not None or query is not None
        if has_ids == has_aql:
            raise AllureValidationError(
                "Exactly one selector must be provided: either 'test_case_ids' or 'aql'/'query' (with page/size). "
                "Supplying neither or both is not allowed."
            )

        # ---- Fields validation / defaulting ----
        if fields is None:
            effective_fields = list(DEFAULT_BULK_TEST_CASE_DETAILS_FIELDS)
        else:
            if not isinstance(fields, list):
                raise AllureValidationError("'fields' must be a list of field names")
            effective_fields = []
            for f in fields:
                if not isinstance(f, str):
                    raise AllureValidationError(f"Invalid field name: {f!r} — field names must be strings")
                if f not in ALLOWED_BULK_TEST_CASE_DETAILS_FIELDS:
                    allowed = ", ".join(sorted(ALLOWED_BULK_TEST_CASE_DETAILS_FIELDS))
                    raise AllureValidationError(f"Unknown field '{f}'. Allowed fields: {allowed}")
                if f not in effective_fields:
                    effective_fields.append(f)
        # id is always included (correlation key)
        if "id" not in effective_fields:
            effective_fields = ["id", *effective_fields]

        # depth validation
        if not isinstance(depth, int) or depth < 1:
            raise AllureValidationError("depth must be a positive integer")

        # ---- Resolve IDs via selector ----
        search_total: int | None = None
        total_pages: int | None = None
        resolved_query: str | None = None
        effective_page = page
        effective_size = size

        if has_ids:
            # Validate IDs
            if test_case_ids is None:
                raise AllureValidationError("test_case_ids must be provided")
            if not isinstance(test_case_ids, list) or not test_case_ids:
                raise AllureValidationError("test_case_ids must be a non-empty list of positive integers")
            for cid in test_case_ids:
                if not isinstance(cid, int) or cid <= 0:
                    raise AllureValidationError(f"Invalid test case ID: {cid!r} — all IDs must be positive integers")
            # Deduplicate preserving order
            seen: set[int] = set()
            deduped: list[int] = []
            for cid in test_case_ids:
                if cid not in seen:
                    seen.add(cid)
                    deduped.append(cid)
            resolved_ids = deduped
            if len(resolved_ids) > MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE:
                raise AllureValidationError(
                    f"test_case_ids must contain at most {MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE} items "
                    f"(got {len(resolved_ids)})"
                )
        else:
            # AQL selector — reuse existing search path (includes its own validation)
            self._validate_project_id(self._project_id)
            self._validate_pagination(page, size)
            # Delegate to search_test_cases for AQL validation and resolution
            search_result = await self.search_test_cases(query=query, aql=aql, page=page, size=size)
            resolved_ids = []
            seen = set()
            for tc in search_result.items:
                tc_id = getattr(tc, "id", None)
                if isinstance(tc_id, int) and tc_id not in seen:
                    seen.add(tc_id)
                    resolved_ids.append(tc_id)
            if len(resolved_ids) > MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE:
                raise AllureValidationError(
                    f"Resolved page must contain at most {MAX_BULK_TEST_CASE_DETAILS_BATCH_SIZE} items "
                    f"(got {len(resolved_ids)})"
                )
            search_total = search_result.total
            total_pages = search_result.total_pages
            effective_page = search_result.page
            effective_size = search_result.size
            resolved_query = aql if aql is not None else query

        total = len(resolved_ids)
        if total == 0:
            return BulkTestCaseDetailsResult(
                total=0,
                succeeded=0,
                failed=0,
                items=[],
                errors=[],
                fields=effective_fields,
                depth=depth,
                page=effective_page if has_aql else None,
                size=effective_size if has_aql else None,
                total_pages=total_pages,
                search_total=search_total,
                query=resolved_query,
            )

        # ---- Bounded concurrent fan-out ----
        semaphore = asyncio.Semaphore(MAX_BULK_TEST_CASE_DETAILS_CONCURRENCY)

        async def fetch_one(idx: int, cid: int) -> TestCaseDetails:
            async with semaphore:
                return await self.get_test_case_details(cid)

        outcomes = await asyncio.gather(
            *(fetch_one(i, cid) for i, cid in enumerate(resolved_ids)),
            return_exceptions=True,
        )

        items: list[TestCaseDetails] = []
        errors: list[BulkItemError] = []
        for idx, outcome in enumerate(outcomes):
            if isinstance(outcome, asyncio.CancelledError):
                raise outcome
            if isinstance(outcome, BaseException):
                if isinstance(outcome, (TestCaseNotFoundError, AllureNotFoundError)):
                    code = "not_found"
                elif isinstance(outcome, AllureValidationError):
                    code = "validation_error"
                elif isinstance(outcome, AllureAPIError):
                    code = "unavailable"
                else:
                    code = "unavailable"
                msg = str(outcome) or type(outcome).__name__
                errors.append(BulkItemError(test_case_id=resolved_ids[idx], code=code, message=msg, index=idx))
            else:
                items.append(outcome)

        return BulkTestCaseDetailsResult(
            total=total,
            succeeded=len(items),
            failed=len(errors),
            items=items,
            errors=errors,
            fields=effective_fields,
            depth=depth,
            page=effective_page if has_aql else None,
            size=effective_size if has_aql else None,
            total_pages=total_pages,
            search_total=search_total,
            query=resolved_query,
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
