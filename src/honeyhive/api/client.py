"""HoneyHive API Client.

This module provides the main HoneyHive client with an ergonomic interface
wrapping the auto-generated API code.

Usage::

    from honeyhive.api import HoneyHive

    client = HoneyHive(data_plane_api_key="your-data-plane-api-key")

    # Sync usage
    configs = client.configurations.list(project_id="your-project-id")

    # Async usage
    configs = await client.configurations.list_async(project_id="your-project-id")
"""

import asyncio
import json
import logging
import math
import os
import re
import sys
import warnings
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    List,
    Optional,
    Tuple,
    TypeVar,
    Union,
    cast,
)

import httpx
from pydantic import Field

# A version check rather than a try/except, so the type checker sees a typed
# decorator on every Python version the SDK supports.
if sys.version_info >= (3, 13):
    from warnings import deprecated
else:
    from typing_extensions import deprecated

from honeyhive._generated.api_config import APIConfig, _raise_http_exception
from honeyhive._generated.models import DatasetVersionDatapoint
from honeyhive._generated.models import (
    GetExperimentRunMetricsResponse as _GetExperimentRunMetricsResponse,
)
from honeyhive._generated.models import UpdateDatasetRequest as UpdateDatasetBody
from honeyhive._generated.models import UpdateMetricRequest as UpdateMetricBody

# Import async services
# Import sync services
from honeyhive._generated.services import Charts_service as charts_svc
from honeyhive._generated.services import Configurations_service as configs_svc
from honeyhive._generated.services import Datapoints_service as datapoints_svc
from honeyhive._generated.services import Datasets_service as datasets_svc
from honeyhive._generated.services import (
    Evaluators_service as evaluators_svc,
)
from honeyhive._generated.services import Events_service as events_svc
from honeyhive._generated.services import Experiments_service as experiments_svc
from honeyhive._generated.services import Metric_Versions_service as metric_versions_svc
from honeyhive._generated.services import Metrics_service as metrics_svc
from honeyhive._generated.services import Sessions_service as sessions_svc
from honeyhive._generated.services import async_Charts_service as charts_svc_async
from honeyhive._generated.services import (
    async_Configurations_service as configs_svc_async,
)
from honeyhive._generated.services import (
    async_Datapoints_service as datapoints_svc_async,
)
from honeyhive._generated.services import async_Datasets_service as datasets_svc_async
from honeyhive._generated.services import (
    async_Evaluators_service as evaluators_svc_async,
)
from honeyhive._generated.services import async_Events_service as events_svc_async
from honeyhive._generated.services import (
    async_Experiments_service as experiments_svc_async,
)
from honeyhive._generated.services import (
    async_Metric_Versions_service as metric_versions_svc_async,
)
from honeyhive._generated.services import async_Metrics_service as metrics_svc_async
from honeyhive._generated.services import async_Sessions_service as sessions_svc_async
from honeyhive.config.resolved import ResolvedConfig

# Import models used in type hints
from honeyhive.models import (
    AddDatapointsResponse,
    AddDatapointsToDatasetRequest,
    BatchCreateDatapointsRequest,
    BatchCreateDatapointsResponse,
    ChartQueryRequest,
    ChartQueryResponse,
    ConfigurationItem,
    CreateChartRequest,
    CreateChartResponse,
    CreateConfigurationRequest,
    CreateConfigurationResponse,
    CreateDatapointRequest,
    CreateDatapointResponse,
    CreateDatasetRequest,
    CreateDatasetResponse,
    CreateEvaluatorRequest,
    CreateEvaluatorResponse,
    CreateMetricRequest,
    CreateMetricResponse,
    CreateMetricVersionRequest,
    CreateMetricVersionResponse,
    DeleteChartResponse,
    DeleteConfigurationResponse,
    DeleteDatapointResponse,
    DeleteDatasetResponse,
    DeleteEvaluatorResponse,
    DeleteExperimentRunResponse,
    DeleteMetricResponse,
    DeployMetricVersionResponse,
    EventExportResponse,
    EventFilter,
    GetChartResponse,
    GetChartsResponse,
    GetDatapointResponse,
    GetDatapointsResponse,
    GetDatasetsResponse,
    GetEvaluatorResponse,
    GetEventsQuery,
    GetEventsResponse,
    GetEventsSchemaResponse,
    GetExperimentCompareEventsResponse,
    GetExperimentRunResponse,
    GetExperimentRunsResponse,
    GetMetricVersionsResponse,
    ListEvaluatorsResponse,
    ListEvaluatorVersionsResponse,
    MetricItem,
    Pagination,
    PatchDatasetVersionResponse,
    PostEventBatchRequest,
    PostEventBatchResponse,
    PostEventRequest,
    PostEventResponse,
    PostExperimentRunRequest,
    PostExperimentRunResponse,
    PostSessionStartResponse,
    PublishEvaluatorResponse,
    PutExperimentRunRequest,
    PutExperimentRunResponse,
    RemoveDatapointResponse,
    ReplaceUpdateEvaluatorRequest,
    ReplaceUpdateEvaluatorResponse,
    StartSessionRequest,
    UnpublishEvaluatorResponse,
    UpdateChartRequest,
    UpdateChartResponse,
    UpdateConfigurationRequest,
    UpdateConfigurationResponse,
    UpdateDatapointRequest,
    UpdateDatapointResponse,
    UpdateDatasetRequest,
    UpdateDatasetResponse,
    UpdateEventRequest,
    UpdateMetricRequest,
    UpdateMetricResponse,
)
from honeyhive.utils.retry import RetryConfig

from ._base import BaseAPI

logger = logging.getLogger(__name__)

# Maximum number of array items to send in a single query string request.
# Real-world URL length limits (8-16 KB) cap practical array sizes at ~170-340
# items for typical 26-char IDs. Batching at 100 keeps us safely within bounds.
QUERY_BATCH_SIZE = 100

# The largest page the dataset version datapoints endpoint serves. A read takes
# as many pages as the version needs.
_VERSION_DATAPOINTS_PAGE_LIMIT = 100

# Default read timeout for event export requests (seconds).
# The default httpx timeout of 5s is too low for large exports (e.g. 7500 events
# can take 30s+). Override via the HH_EXPORT_TIMEOUT_SECONDS env var.
_DEFAULT_EXPORT_READ_TIMEOUT = 300.0


def _build_export_timeout() -> httpx.Timeout:
    """Build the timeout for export HTTP clients.

    Reads the ``HH_EXPORT_TIMEOUT_SECONDS`` environment variable (if set) to
    override the default read timeout.  Connect / write / pool timeouts stay
    short so unreachable hosts fail fast.
    """
    read = _DEFAULT_EXPORT_READ_TIMEOUT
    env_val = os.environ.get("HH_EXPORT_TIMEOUT_SECONDS")
    if env_val is not None:
        try:
            parsed = float(env_val)
            if parsed > 0:
                read = parsed
            else:
                logger.warning(
                    "HH_EXPORT_TIMEOUT_SECONDS must be positive, got %s; "
                    "using default %s",
                    env_val,
                    _DEFAULT_EXPORT_READ_TIMEOUT,
                )
        except (ValueError, TypeError):
            logger.warning(
                "HH_EXPORT_TIMEOUT_SECONDS is not a valid number: %r; using default %s",
                env_val,
                _DEFAULT_EXPORT_READ_TIMEOUT,
            )
    return httpx.Timeout(connect=10.0, read=read, write=30.0, pool=10.0)


EXPORT_TIMEOUT = _build_export_timeout()


def _resolve_api_timeout(explicit: Optional[float]) -> Optional[float]:
    """Resolve the general request timeout for the API client.

    Precedence: explicit ``timeout`` argument > ``HH_API_TIMEOUT`` env var.
    Returns ``None`` when nothing is configured, signalling the caller to leave
    the ``APIConfig`` default (5.0s) untouched. An invalid or non-positive value
    warns and falls back to ``None`` (i.e. the default) — httpx treats
    ``timeout=0`` as "time out immediately", which would break every request.
    """
    if explicit is not None:
        if explicit <= 0:
            logger.warning("timeout must be positive, got %r; using default", explicit)
            return None
        return explicit
    env_val = os.environ.get("HH_API_TIMEOUT")
    if env_val is None:
        return None
    try:
        parsed = float(env_val)
    except (ValueError, TypeError):
        logger.warning(
            "HH_API_TIMEOUT is not a valid number: %r; using default", env_val
        )
        return None
    if parsed <= 0:
        logger.warning(
            "HH_API_TIMEOUT must be positive, got %r; using default", env_val
        )
        return None
    return parsed


T = TypeVar("T")


def _chunk_list(items: List[T], size: int) -> List[List[T]]:
    """Split a list into chunks of the given size."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def _warn_call_without_project_id(
    namespace: str, method: str, *, stacklevel: int = 4
) -> None:
    """Warn that a method taking ``project_id`` was called without it.

    A ``DeprecationWarning`` is shown only when it is attributed to the
    caller's code. The default ``stacklevel`` counts this helper, the calling
    method, and the timestamp wrapper ``BaseAPI`` puts around every public
    method, so the warning lands on the line that called the method. That is
    right only in the body of a public method of a ``BaseAPI`` subclass. A
    caller anywhere else passes its own count: this helper, plus every SDK
    frame between it and the code that called the SDK.

    The message names v2.0, as every other deprecation in this SDK does. That
    is this package's next major version, and the other HoneyHive SDKs number
    their versions separately, so their warnings say "the next major version".
    """
    warnings.warn(
        f"Calling {namespace}.{method}() without project_id is deprecated and will "
        "stop working in v2.0. Pass project_id, and configure a data plane API "
        "key with data_plane_api_key or the HH_DATA_PLANE_API_KEY environment "
        "variable.",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


def _warn_ignored_project_argument() -> None:
    """Warn that a method was given a ``project`` argument it ignores.

    The ``stacklevel`` counts the frames ``_warn_call_without_project_id``
    counts by default, so this is called only from the body of a public method
    of a ``BaseAPI`` subclass.
    """
    warnings.warn(
        "The 'project' parameter is ignored. It is deprecated and will be "
        "removed in v2.0. Name the project with project_id, which takes the "
        "project's ID.",
        DeprecationWarning,
        stacklevel=4,
    )


def _warn_ignored_metric_filters(method: str) -> None:
    """Warn that a metrics list method was given ``project`` or ``name``, which it ignores.

    The ``stacklevel`` counts the frames ``_warn_call_without_project_id``
    counts by default, so this is called only from the body of a public method
    of a ``BaseAPI`` subclass. ``method`` names that method, so an alias warns
    in its own name.
    """
    warnings.warn(
        "The 'project' and 'name' parameters are no longer supported for "
        f"metrics.{method}() and will be removed in v2.0.",
        DeprecationWarning,
        stacklevel=4,
    )


def _warn_deprecated_configuration_write(method: str) -> None:
    """Warn that a method that creates, updates or deletes a configuration was called.

    No data plane route writes configurations, so the warning names no
    replacement. The ``stacklevel`` counts the frames
    ``_warn_call_without_project_id`` counts by default, so this is called only
    from the body of a public method of a ``BaseAPI`` subclass. ``method``
    names that method, so an alias warns in its own name.
    """
    warnings.warn(
        f"configurations.{method}() is deprecated and will be removed in v2.0.",
        DeprecationWarning,
        stacklevel=4,
    )


# The bounds the older export operation gives a date range that has only one.
# The project-scoped search requires both.
_SEARCH_EARLIEST = "1970-01-01T00:00:00.000Z"
_SEARCH_LATEST = "2099-12-31T23:59:59.999Z"

_SEARCH_LIMIT_DEFAULT = 1000
_SEARCH_LIMIT_MAX = 1000
_SEARCH_PAGE_DEFAULT = 1

_LEADING_INTEGER = re.compile(r"\s*([+-]?[0-9]+)")


def _search_count(value: Any, default: int) -> Union[int, float]:
    """A ``limit`` or ``page`` argument as the older export operation reads it.

    A string counts by its leading integer, so ``"12abc"`` is 12. A ``bool`` is
    not a number. A value that is not a number, or is not above zero, becomes
    ``default``.
    """
    number: Union[int, float, None] = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = value
    elif isinstance(value, str):
        match = _LEADING_INTEGER.match(value)
        if match:
            number = int(match.group(1))
    if number is None or number <= 0:
        return default
    if isinstance(number, float) and not math.isfinite(number):
        return default
    return number


def _search_date_range(date_range: Any) -> Optional[Dict[str, str]]:
    """An export ``date_range`` as the project-scoped search takes it.

    The bounds come from ``$gte`` and ``$lte``, or from ``gte`` and ``lte``
    where those are absent. A number bound is absent, as the older export
    operation reads it. With one bound absent, the range runs to the widest
    value the search accepts. With both absent there is no range. A JSON
    string is read as the object it holds. The timestamps are sent as given.

    Raises:
        TypeError: A bound is neither a string nor a number. The older export
            request fails to encode such a bound, so a call that passes one
            fails with or without ``project_id``.
    """
    if isinstance(date_range, str):
        try:
            date_range = json.loads(date_range)
        except ValueError:
            return None
    if not isinstance(date_range, dict):
        return None

    def bound(key: str, bare_key: str) -> Optional[str]:
        value = date_range.get(key)
        if value is None:
            key, value = bare_key, date_range.get(bare_key)
        if value is None or isinstance(value, str):
            return value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return None
        raise TypeError(
            f"date_range[{key!r}] must be an ISO 8601 timestamp string, not "
            f"{type(value).__name__}"
        )

    start = bound("$gte", "gte")
    end = bound("$lte", "lte")
    if not start and not end:
        return None
    return {
        "start_time": _SEARCH_EARLIEST if start is None else start,
        "end_time": _SEARCH_LATEST if end is None else end,
    }


def _scoped_search_body(
    filters_data: List[Dict[str, Any]], date_range: Any, limit: Any, page: Any
) -> Dict[str, Any]:
    """The project-scoped search body for the arguments of an export call.

    The search refuses what the older export operation accepts and corrects,
    so each rule here must match that operation's: the date range keys and the
    bound it fills in, and the ``limit`` and ``page`` it substitutes and caps.
    A call that works without ``project_id`` then works with it. The body
    never carries ``project`` or ``projections``, which the older operation
    ignores and the search refuses.
    """
    body: Dict[str, Any] = {
        "filters": filters_data,
        "limit": min(_search_count(limit, _SEARCH_LIMIT_DEFAULT), _SEARCH_LIMIT_MAX),
        "page": _search_count(page, _SEARCH_PAGE_DEFAULT),
    }
    search_date_range = _search_date_range(date_range)
    if search_date_range is not None:
        body["dateRange"] = search_date_range
    return body


def _split_dataset_update(
    request: UpdateDatasetRequest,
) -> Tuple[str, UpdateDatasetBody]:
    """The dataset an update request names, and the body without it.

    The project-scoped operation takes ``dataset_id`` in its path and refuses
    it in the body.
    """
    if not request.dataset_id:
        raise ValueError("UpdateDatasetRequest.dataset_id is required")
    body = UpdateDatasetBody(
        **request.model_dump(exclude={"dataset_id"}, exclude_none=True)
    )
    return request.dataset_id, body


def _version_label_request(
    project_id: str, dataset_id: str, version: int, label: Optional[str]
) -> Tuple[str, Dict[str, Optional[str]]]:
    """The path and body that set or clear one dataset version's label.

    The generated ``updateDatasetVersion`` drops a ``None`` label from the
    body, and the API refuses a body without ``label``. This body keeps the
    ``None``, which the API reads as clearing the label.
    """
    path = f"/v1/projects/{project_id}/datasets/{dataset_id}/versions/{version}"
    return path, {"label": label}


def _version_label_response(response: httpx.Response) -> PatchDatasetVersionResponse:
    """The labeled version, or the API's error raised as ``HTTPException``."""
    if response.status_code != 200:
        _raise_http_exception("updateDatasetVersion", response)
    return PatchDatasetVersionResponse(**response.json())


class _MetricUpdateBody(UpdateMetricRequest):
    """A metric update request whose dump leaves out ``id``."""

    id: str = Field(validation_alias="id", exclude=True)


def _split_metric_update(
    request: UpdateMetricRequest,
) -> Tuple[str, UpdateMetricBody]:
    """The metric an update request names, and the body without it.

    Both path-id operations, the flat one and the project-scoped one, take
    ``metric_id`` in their path and refuse it in the body. The body is the
    request's own JSON without ``id``. The id is not checked here: an empty
    one sends a request the server refuses, and raising before sending would
    change the exception a caller catches.
    """
    body = _MetricUpdateBody.model_construct(**dict(request))
    # The generated function only calls ``model_dump(exclude_none=True)`` on
    # ``data``. This body keeps the request's types for ``threshold`` and
    # ``categories``, so that dump keeps the nulls nested in them. Validating
    # into the generated model drops those nulls, and the server refuses a
    # category without its ``score``.
    return request.id, cast(UpdateMetricBody, body)


class ChartsAPI(BaseAPI):
    """Charts API.

    Every method takes an optional ``project_id``. With it, the request names
    the project in its path and is sent with the data plane API key. Without
    it, the request acts on the classic API key's project, is sent with that
    key, and issues a ``DeprecationWarning``.

    Each public method warns and then calls its private core, which sends the
    request and never warns. SDK code that reaches a chart operation calls the
    core, so the warning reaches only a caller who can pass ``project_id``.
    """

    def list(self, *, project_id: Optional[str] = None) -> GetChartsResponse:
        """List the charts in a project.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            project_id: The project whose charts are listed. Omitting it lists
                the classic API key's charts, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "list")
        return self._list(project_id=project_id)

    def get(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> GetChartResponse:
        """Get a chart by ID.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            chart_id: The chart to get.
            project_id: The project that owns the chart. Omitting it reads from
                the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "get")
        return self._get(chart_id, project_id=project_id)

    def create(
        self, request: CreateChartRequest, *, project_id: Optional[str] = None
    ) -> CreateChartResponse:
        """Create a chart.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            request: The chart to create.
            project_id: The project the chart is created in. Omitting it creates
                it in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "create")
        return self._create(request, project_id=project_id)

    def update(
        self,
        chart_id: str,
        request: UpdateChartRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateChartResponse:
        """Update a chart. Only the fields set in ``request`` are changed.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            chart_id: The chart to update.
            request: The fields to change.
            project_id: The project that owns the chart. Omitting it updates it
                in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "update")
        return self._update(chart_id, request, project_id=project_id)

    def delete(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> DeleteChartResponse:
        """Delete a chart and remove it from the project's dashboards.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            chart_id: The chart to delete.
            project_id: The project that owns the chart. Omitting it deletes it
                from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "delete")
        return self._delete(chart_id, project_id=project_id)

    async def list_async(
        self, *, project_id: Optional[str] = None
    ) -> GetChartsResponse:
        """List the charts in a project asynchronously. See ``list()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "list_async")
        return await self._list_async(project_id=project_id)

    async def get_async(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> GetChartResponse:
        """Get a chart by ID asynchronously. See ``get()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "get_async")
        return await self._get_async(chart_id, project_id=project_id)

    async def create_async(
        self, request: CreateChartRequest, *, project_id: Optional[str] = None
    ) -> CreateChartResponse:
        """Create a chart asynchronously. See ``create()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "create_async")
        return await self._create_async(request, project_id=project_id)

    async def update_async(
        self,
        chart_id: str,
        request: UpdateChartRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateChartResponse:
        """Update a chart asynchronously. See ``update()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "update_async")
        return await self._update_async(chart_id, request, project_id=project_id)

    async def delete_async(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> DeleteChartResponse:
        """Delete a chart asynchronously. See ``delete()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("charts", "delete_async")
        return await self._delete_async(chart_id, project_id=project_id)

    def query(
        self, request: ChartQueryRequest, *, project_id: str
    ) -> ChartQueryResponse:
        """Aggregate a project's events into one chart result.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``

        Args:
            request: The date range, filters, and query to run. The filters
                must include an ``event_type`` filter.
            project_id: The project whose events are queried.
        """
        return charts_svc.queryChart(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def query_async(
        self, request: ChartQueryRequest, *, project_id: str
    ) -> ChartQueryResponse:
        """Aggregate a project's events asynchronously. See ``query()``.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``
        """
        return await charts_svc_async.queryChart(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    # ---- Cores: send the request, never warn ----

    def _list(self, *, project_id: Optional[str] = None) -> GetChartsResponse:
        """The request ``list()`` sends."""
        if project_id is None:
            return charts_svc.getChartsLegacy(self._api_config)
        return charts_svc.getCharts(self._data_plane_api_config, project_id=project_id)

    def _get(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> GetChartResponse:
        """The request ``get()`` sends."""
        if project_id is None:
            return charts_svc.getChartLegacy(self._api_config, chart_id=chart_id)
        return charts_svc.getChart(
            self._data_plane_api_config, project_id=project_id, chart_id=chart_id
        )

    def _create(
        self, request: CreateChartRequest, *, project_id: Optional[str] = None
    ) -> CreateChartResponse:
        """The request ``create()`` sends."""
        if project_id is None:
            return charts_svc.createChartLegacy(self._api_config, data=request)
        return charts_svc.createChart(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _update(
        self,
        chart_id: str,
        request: UpdateChartRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateChartResponse:
        """The request ``update()`` sends."""
        if project_id is None:
            return charts_svc.updateChartLegacy(
                self._api_config, chart_id=chart_id, data=request
            )
        return charts_svc.updateChart(
            self._data_plane_api_config,
            project_id=project_id,
            chart_id=chart_id,
            data=request,
        )

    def _delete(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> DeleteChartResponse:
        """The request ``delete()`` sends."""
        if project_id is None:
            return charts_svc.deleteChartLegacy(self._api_config, chart_id=chart_id)
        return charts_svc.deleteChart(
            self._data_plane_api_config, project_id=project_id, chart_id=chart_id
        )

    async def _list_async(
        self, *, project_id: Optional[str] = None
    ) -> GetChartsResponse:
        """The request ``list_async()`` sends."""
        if project_id is None:
            return await charts_svc_async.getChartsLegacy(self._api_config)
        return await charts_svc_async.getCharts(
            self._data_plane_api_config, project_id=project_id
        )

    async def _get_async(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> GetChartResponse:
        """The request ``get_async()`` sends."""
        if project_id is None:
            return await charts_svc_async.getChartLegacy(
                self._api_config, chart_id=chart_id
            )
        return await charts_svc_async.getChart(
            self._data_plane_api_config, project_id=project_id, chart_id=chart_id
        )

    async def _create_async(
        self, request: CreateChartRequest, *, project_id: Optional[str] = None
    ) -> CreateChartResponse:
        """The request ``create_async()`` sends."""
        if project_id is None:
            return await charts_svc_async.createChartLegacy(
                self._api_config, data=request
            )
        return await charts_svc_async.createChart(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _update_async(
        self,
        chart_id: str,
        request: UpdateChartRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateChartResponse:
        """The request ``update_async()`` sends."""
        if project_id is None:
            return await charts_svc_async.updateChartLegacy(
                self._api_config, chart_id=chart_id, data=request
            )
        return await charts_svc_async.updateChart(
            self._data_plane_api_config,
            project_id=project_id,
            chart_id=chart_id,
            data=request,
        )

    async def _delete_async(
        self, chart_id: str, *, project_id: Optional[str] = None
    ) -> DeleteChartResponse:
        """The request ``delete_async()`` sends."""
        if project_id is None:
            return await charts_svc_async.deleteChartLegacy(
                self._api_config, chart_id=chart_id
            )
        return await charts_svc_async.deleteChart(
            self._data_plane_api_config, project_id=project_id, chart_id=chart_id
        )


class EvaluatorsAPI(BaseAPI):
    """Project-scoped evaluator management using a data plane fine-grained key."""

    def create(
        self, request: CreateEvaluatorRequest, *, project_id: str
    ) -> CreateEvaluatorResponse:
        """Create an evaluator and its first version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.post``;
            ``publish=True`` also requires ``project.evaluator.publish``
        """
        return evaluators_svc.createEvaluator(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def create_async(
        self, request: CreateEvaluatorRequest, *, project_id: str
    ) -> CreateEvaluatorResponse:
        """Asynchronously create an evaluator and its first version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.post``;
            ``publish=True`` also requires ``project.evaluator.publish``
        """
        return await evaluators_svc_async.createEvaluator(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def list(
        self,
        *,
        project_id: str,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        published: Optional[bool] = None,
        type: Optional[str] = None,
    ) -> ListEvaluatorsResponse:
        """List active evaluators, optionally filtered by definition type.

        Set ``published=True`` to select published definitions.
        The ``type`` filter accepts ``python``, ``llm``, or ``human``.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.list``
        """
        return evaluators_svc.listEvaluators(
            self._data_plane_api_config,
            project_id=project_id,
            page=page,
            limit=limit,
            published=published,
            type=type,
        )

    async def list_async(
        self,
        *,
        project_id: str,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        published: Optional[bool] = None,
        type: Optional[str] = None,
    ) -> ListEvaluatorsResponse:
        """Asynchronously list active evaluators, optionally filtered by definition type.

        Set ``published=True`` to select published definitions.
        The ``type`` filter accepts ``python``, ``llm``, or ``human``.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.list``
        """
        return await evaluators_svc_async.listEvaluators(
            self._data_plane_api_config,
            project_id=project_id,
            page=page,
            limit=limit,
            published=published,
            type=type,
        )

    def get(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> GetEvaluatorResponse:
        """Get the latest evaluator version by ID or slug.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.get``
        """
        return evaluators_svc.getEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )

    async def get_async(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> GetEvaluatorResponse:
        """Asynchronously get the latest evaluator version by ID or slug.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.get``
        """
        return await evaluators_svc_async.getEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )

    def replace(
        self,
        evaluator_id_or_slug: str,
        request: ReplaceUpdateEvaluatorRequest,
        *,
        project_id: str,
    ) -> ReplaceUpdateEvaluatorResponse:
        """Replace the complete evaluator definition.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.update``;
            ``publish=True`` also requires ``project.evaluator.publish``
        """
        return evaluators_svc.replaceEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            data=request,
        )

    async def replace_async(
        self,
        evaluator_id_or_slug: str,
        request: ReplaceUpdateEvaluatorRequest,
        *,
        project_id: str,
    ) -> ReplaceUpdateEvaluatorResponse:
        """Asynchronously replace the complete evaluator definition.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.update``;
            ``publish=True`` also requires ``project.evaluator.publish``
        """
        return await evaluators_svc_async.replaceEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            data=request,
        )

    def archive(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> DeleteEvaluatorResponse:
        """Archive an evaluator and clear its publication pointer.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.delete``
        """
        return evaluators_svc.archiveEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )

    async def archive_async(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> DeleteEvaluatorResponse:
        """Asynchronously archive an evaluator and clear its publication pointer.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.delete``
        """
        return await evaluators_svc_async.archiveEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )

    def list_versions(
        self,
        evaluator_id_or_slug: str,
        *,
        project_id: str,
        page: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> ListEvaluatorVersionsResponse:
        """List immutable evaluator versions in descending order.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.list``
        """
        return evaluators_svc.listEvaluatorVersions(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            page=page,
            limit=limit,
        )

    async def list_versions_async(
        self,
        evaluator_id_or_slug: str,
        *,
        project_id: str,
        page: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> ListEvaluatorVersionsResponse:
        """Asynchronously list immutable evaluator versions in descending order.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.list``
        """
        return await evaluators_svc_async.listEvaluatorVersions(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            page=page,
            limit=limit,
        )

    def get_version(
        self, evaluator_id_or_slug: str, version: int, *, project_id: str
    ) -> GetEvaluatorResponse:
        """Get a specific immutable evaluator version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.get``
        """
        return evaluators_svc.getEvaluatorVersion(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            version=version,
        )

    async def get_version_async(
        self, evaluator_id_or_slug: str, version: int, *, project_id: str
    ) -> GetEvaluatorResponse:
        """Asynchronously get a specific immutable evaluator version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.get``
        """
        return await evaluators_svc_async.getEvaluatorVersion(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            version=version,
        )

    def publish(
        self, evaluator_id_or_slug: str, version: int, *, project_id: str
    ) -> PublishEvaluatorResponse:
        """Publish an existing evaluator version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.publish``
        """
        return evaluators_svc.publishEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            version=version,
        )

    async def publish_async(
        self, evaluator_id_or_slug: str, version: int, *, project_id: str
    ) -> PublishEvaluatorResponse:
        """Asynchronously publish an existing evaluator version.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.publish``
        """
        return await evaluators_svc_async.publishEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
            version=version,
        )

    def unpublish(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> UnpublishEvaluatorResponse:
        """Clear the evaluator publication pointer.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.publish``
        """
        return evaluators_svc.unpublishEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )

    async def unpublish_async(
        self, evaluator_id_or_slug: str, *, project_id: str
    ) -> UnpublishEvaluatorResponse:
        """Asynchronously clear the evaluator publication pointer.

        Accepted keys:
            Data plane fine-grained API key with ``project.evaluator.publish``
        """
        return await evaluators_svc_async.unpublishEvaluator(
            self._data_plane_api_config,
            project_id=project_id,
            evaluator_id_or_slug=evaluator_id_or_slug,
        )


class ConfigurationsAPI(BaseAPI):
    """Configurations API.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method, alias included, warns in its own name and then
    calls its private core, which sends the request and never warns. SDK code
    that reaches the operation calls the core, so the warning reaches only a
    caller who can pass ``project_id``.

    Only the methods that list configurations take ``project_id``. The methods
    that create, update and delete a configuration are deprecated, because no
    data plane route writes configurations. Each of them, alias included, also
    warns in its own name and then calls its private core.
    """

    # Sync methods
    def list(
        self, project: Optional[str] = None, *, project_id: Optional[str] = None
    ) -> List[ConfigurationItem]:
        """List configurations.

        Accepted keys:
            Data plane fine-grained API key with ``project.config.list``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            project_id: The project to list configurations in. Without it, the
                call lists the classic key's project, which is deprecated.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("configurations", "list")
        return self._list(project_id=project_id)

    @deprecated(
        "configurations.create() is deprecated and will be removed in v2.0.",
        category=None,
    )
    def create(
        self, request: CreateConfigurationRequest
    ) -> CreateConfigurationResponse:
        """Create a configuration.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("create")
        return self._create("create", request)

    @deprecated(
        "configurations.update() is deprecated and will be removed in v2.0.",
        category=None,
    )
    def update(
        self, id: str, request: UpdateConfigurationRequest
    ) -> UpdateConfigurationResponse:
        """Update a configuration.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("update")
        return self._update("update", id, request)

    @deprecated(
        "configurations.delete() is deprecated and will be removed in v2.0.",
        category=None,
    )
    def delete(self, id: str) -> DeleteConfigurationResponse:
        """Delete a configuration.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("delete")
        return self._delete("delete", id)

    # Async methods
    async def list_async(
        self, project: Optional[str] = None, *, project_id: Optional[str] = None
    ) -> List[ConfigurationItem]:
        """List configurations asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project.config.list``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            project_id: The project to list configurations in. Without it, the
                call lists the classic key's project, which is deprecated.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("configurations", "list_async")
        return await self._list_async(project_id=project_id)

    @deprecated(
        "configurations.create_async() is deprecated and will be removed in v2.0.",
        category=None,
    )
    async def create_async(
        self, request: CreateConfigurationRequest
    ) -> CreateConfigurationResponse:
        """Create a configuration asynchronously.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("create_async")
        return await self._create_async("create_async", request)

    @deprecated(
        "configurations.update_async() is deprecated and will be removed in v2.0.",
        category=None,
    )
    async def update_async(
        self, id: str, request: UpdateConfigurationRequest
    ) -> UpdateConfigurationResponse:
        """Update a configuration asynchronously.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("update_async")
        return await self._update_async("update_async", id, request)

    @deprecated(
        "configurations.delete_async() is deprecated and will be removed in v2.0.",
        category=None,
    )
    async def delete_async(self, id: str) -> DeleteConfigurationResponse:
        """Delete a configuration asynchronously.

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("delete_async")
        return await self._delete_async("delete_async", id)

    # Backwards compatible aliases
    def get_configuration(
        self, id: str, *, project_id: Optional[str] = None
    ) -> List[ConfigurationItem]:
        """Get a configuration (backwards compatible alias).

        No operation gets one configuration, so this returns every
        configuration in the project, whatever ``id`` is.

        Accepted keys:
            Data plane fine-grained API key with ``project.config.list``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)
        """
        del id
        if project_id is None:
            _warn_call_without_project_id("configurations", "get_configuration")
        return self._list(project_id=project_id)

    @deprecated(
        "configurations.create_configuration() is deprecated and will be removed in "
        "v2.0.",
        category=None,
    )
    def create_configuration(
        self, request: CreateConfigurationRequest
    ) -> CreateConfigurationResponse:
        """Create a configuration (backwards compatible alias).

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("create_configuration")
        return self._create("create_configuration", request)

    @deprecated(
        "configurations.update_configuration() is deprecated and will be removed in "
        "v2.0.",
        category=None,
    )
    def update_configuration(
        self, id: str, request: UpdateConfigurationRequest
    ) -> UpdateConfigurationResponse:
        """Update a configuration (backwards compatible alias).

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("update_configuration")
        return self._update("update_configuration", id, request)

    @deprecated(
        "configurations.delete_configuration() is deprecated and will be removed in "
        "v2.0.",
        category=None,
    )
    def delete_configuration(self, id: str) -> DeleteConfigurationResponse:
        """Delete a configuration (backwards compatible alias).

        Deprecated: configurations cannot be written with a data plane API
        key, and this method will be removed in v2.0.

        Accepted keys:
            Classic API key (deprecated)
        """
        _warn_deprecated_configuration_write("delete_configuration")
        return self._delete("delete_configuration", id)

    def list_configurations(
        self, project: Optional[str] = None, *, project_id: Optional[str] = None
    ) -> List[ConfigurationItem]:
        """List configurations (backwards compatible alias).

        Accepted keys:
            Data plane fine-grained API key with ``project.config.list``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("configurations", "list_configurations")
        return self._list(project_id=project_id)

    # ---- Cores: send the request, never warn ----

    def _list(self, *, project_id: Optional[str] = None) -> List[ConfigurationItem]:
        if project_id is None:
            response = configs_svc.getConfigurationsLegacy(self._api_config)
        else:
            response = configs_svc.getConfigurations(
                self._data_plane_api_config, project_id=project_id
            )
        # The public methods return the list the response wraps.
        return response.configurations

    async def _list_async(
        self, *, project_id: Optional[str] = None
    ) -> List[ConfigurationItem]:
        if project_id is None:
            response = await configs_svc_async.getConfigurationsLegacy(self._api_config)
        else:
            response = await configs_svc_async.getConfigurations(
                self._data_plane_api_config, project_id=project_id
            )
        return response.configurations

    # Each write core takes the public method's name, so a call without a
    # classic API key is refused in the name the caller used.

    def _create(
        self, method: str, request: CreateConfigurationRequest
    ) -> CreateConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return configs_svc.createConfiguration(self._api_config, data=request)

    def _update(
        self, method: str, id: str, request: UpdateConfigurationRequest
    ) -> UpdateConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return configs_svc.updateConfiguration(
            self._api_config, configId=id, data=request
        )

    def _delete(self, method: str, id: str) -> DeleteConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return configs_svc.deleteConfiguration(self._api_config, configId=id)

    async def _create_async(
        self, method: str, request: CreateConfigurationRequest
    ) -> CreateConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return await configs_svc_async.createConfiguration(
            self._api_config, data=request
        )

    async def _update_async(
        self, method: str, id: str, request: UpdateConfigurationRequest
    ) -> UpdateConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return await configs_svc_async.updateConfiguration(
            self._api_config, configId=id, data=request
        )

    async def _delete_async(self, method: str, id: str) -> DeleteConfigurationResponse:
        self._require_classic_api_key(f"configurations.{method}")
        return await configs_svc_async.deleteConfiguration(
            self._api_config, configId=id
        )


class DatapointsAPI(BaseAPI):
    """Datapoints API.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method, alias included, warns in its own name and then
    calls its private core, which sends the request and never warns. SDK code
    that reaches the operation calls the core, so the warning reaches only a
    caller who can pass ``project_id``.
    """

    # Sync methods
    def list(
        self,
        datapoint_ids: Optional[List[str]] = None,
        dataset_name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatapointsResponse:
        """List datapoints.

        When datapoint_ids exceeds QUERY_BATCH_SIZE, requests are automatically
        batched to stay within URL length limits and the results are merged.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            datapoint_ids: Optional list of datapoint IDs to fetch.
            dataset_name: Optional dataset name to filter by.
            project_id: The project whose datapoints are listed. Omitting it
                lists the classic API key's datapoints, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "list")
        return self._list(datapoint_ids, dataset_name, project_id=project_id)

    def get(self, id: str, *, project_id: Optional[str] = None) -> GetDatapointResponse:
        """Get a datapoint by ID.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            id: The datapoint to get.
            project_id: The project that owns the datapoint. Omitting it reads
                from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "get")
        return self._get(id, project_id=project_id)

    def create(
        self, request: CreateDatapointRequest, *, project_id: Optional[str] = None
    ) -> CreateDatapointResponse:
        """Create a datapoint.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "create")
        return self._create(request, project_id=project_id)

    def create_batch(
        self, request: BatchCreateDatapointsRequest, *, project_id: Optional[str] = None
    ) -> BatchCreateDatapointsResponse:
        """Create datapoints from the events ``request.checkState`` checks.

        A data plane API key needs both ``project.datapoint.post`` and
        ``project.event.get`` for the project, and also
        ``project.dataset.post`` when ``request.dataset_id`` is set.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "create_batch")
        return self._create_batch(request, project_id=project_id)

    def update(
        self,
        id: str,
        request: UpdateDatapointRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateDatapointResponse:
        """Update a datapoint.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "update")
        return self._update(id, request, project_id=project_id)

    def delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatapointResponse:
        """Delete a datapoint and remove it from every dataset and dataset version.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            id: The datapoint to delete.
            project_id: The project that owns the datapoint. Omitting it deletes
                it from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "delete")
        return self._delete(id, project_id=project_id)

    # Async methods
    async def list_async(
        self,
        datapoint_ids: Optional[List[str]] = None,
        dataset_name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatapointsResponse:
        """List datapoints asynchronously. See ``list()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "list_async")
        return await self._list_async(
            datapoint_ids, dataset_name, project_id=project_id
        )

    async def get_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> GetDatapointResponse:
        """Get a datapoint by ID asynchronously. See ``get()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "get_async")
        return await self._get_async(id, project_id=project_id)

    async def create_async(
        self, request: CreateDatapointRequest, *, project_id: Optional[str] = None
    ) -> CreateDatapointResponse:
        """Create a datapoint asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "create_async")
        return await self._create_async(request, project_id=project_id)

    async def create_batch_async(
        self, request: BatchCreateDatapointsRequest, *, project_id: Optional[str] = None
    ) -> BatchCreateDatapointsResponse:
        """Create datapoints from events asynchronously. See ``create_batch()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "create_batch_async")
        return await self._create_batch_async(request, project_id=project_id)

    async def update_async(
        self,
        id: str,
        request: UpdateDatapointRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateDatapointResponse:
        """Update a datapoint asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "update_async")
        return await self._update_async(id, request, project_id=project_id)

    async def delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatapointResponse:
        """Delete a datapoint asynchronously. See ``delete()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "delete_async")
        return await self._delete_async(id, project_id=project_id)

    # Backwards compatible aliases
    def get_datapoint(
        self, id: str, *, project_id: Optional[str] = None
    ) -> GetDatapointResponse:
        """Get a datapoint by ID (backwards compatible alias for get()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "get_datapoint")
        return self._get(id, project_id=project_id)

    def create_datapoint(
        self, request: CreateDatapointRequest, *, project_id: Optional[str] = None
    ) -> CreateDatapointResponse:
        """Create a datapoint (backwards compatible alias for create()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "create_datapoint")
        return self._create(request, project_id=project_id)

    def update_datapoint(
        self,
        id: str,
        request: UpdateDatapointRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateDatapointResponse:
        """Update a datapoint (backwards compatible alias for update()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "update_datapoint")
        return self._update(id, request, project_id=project_id)

    def delete_datapoint(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatapointResponse:
        """Delete a datapoint (backwards compatible alias for delete()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "delete_datapoint")
        return self._delete(id, project_id=project_id)

    def list_datapoints(
        self,
        datapoint_ids: Optional[List[str]] = None,
        dataset_name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatapointsResponse:
        """List datapoints (backwards compatible alias for list()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datapoints", "list_datapoints")
        return self._list(datapoint_ids, dataset_name, project_id=project_id)

    # ---- Cores: send the request, never warn ----

    def _list(
        self,
        datapoint_ids: Optional[List[str]] = None,
        dataset_name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatapointsResponse:
        """The request ``list()`` sends, one per ``QUERY_BATCH_SIZE`` chunk of ids."""

        def send(ids: Optional[List[str]]) -> GetDatapointsResponse:
            if project_id is None:
                return datapoints_svc.getDatapointsLegacy(
                    self._api_config, datapoint_ids=ids, dataset_name=dataset_name
                )
            return datapoints_svc.getDatapoints(
                self._data_plane_api_config,
                project_id=project_id,
                datapoint_ids=ids,
                dataset_name=dataset_name,
            )

        # Batch if the list is large enough to risk exceeding URL length limits.
        if datapoint_ids and len(datapoint_ids) > QUERY_BATCH_SIZE:
            all_datapoints: List[Any] = []
            batches = _chunk_list(datapoint_ids, QUERY_BATCH_SIZE)
            for i, batch in enumerate(batches):
                try:
                    resp = send(batch)
                except Exception:
                    logger.warning(
                        "Batch %d/%d failed (%d IDs)", i + 1, len(batches), len(batch)
                    )
                    raise
                all_datapoints.extend(resp.datapoints)
            # Skip re-validation — items are already validated Datapoint instances.
            return GetDatapointsResponse.model_construct(datapoints=all_datapoints)

        return send(datapoint_ids)

    async def _list_async(
        self,
        datapoint_ids: Optional[List[str]] = None,
        dataset_name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatapointsResponse:
        """The request ``list_async()`` sends, one per ``QUERY_BATCH_SIZE`` chunk of ids."""

        async def send(ids: Optional[List[str]]) -> GetDatapointsResponse:
            if project_id is None:
                return await datapoints_svc_async.getDatapointsLegacy(
                    self._api_config, datapoint_ids=ids, dataset_name=dataset_name
                )
            return await datapoints_svc_async.getDatapoints(
                self._data_plane_api_config,
                project_id=project_id,
                datapoint_ids=ids,
                dataset_name=dataset_name,
            )

        # Batch if the list is large enough to risk exceeding URL length limits.
        if datapoint_ids and len(datapoint_ids) > QUERY_BATCH_SIZE:
            batches = _chunk_list(datapoint_ids, QUERY_BATCH_SIZE)
            resps = await asyncio.gather(*(send(batch) for batch in batches))
            all_datapoints: List[Any] = []
            for resp in resps:
                all_datapoints.extend(resp.datapoints)
            # Skip re-validation — items are already validated Datapoint instances.
            return GetDatapointsResponse.model_construct(datapoints=all_datapoints)

        return await send(datapoint_ids)

    def _get(
        self, id: str, *, project_id: Optional[str] = None
    ) -> GetDatapointResponse:
        """The request ``get()`` sends."""
        if project_id is None:
            return datapoints_svc.getDatapointLegacy(self._api_config, datapoint_id=id)
        return datapoints_svc.getDatapoint(
            self._data_plane_api_config, project_id=project_id, datapoint_id=id
        )

    async def _get_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> GetDatapointResponse:
        """The request ``get_async()`` sends."""
        if project_id is None:
            return await datapoints_svc_async.getDatapointLegacy(
                self._api_config, datapoint_id=id
            )
        return await datapoints_svc_async.getDatapoint(
            self._data_plane_api_config, project_id=project_id, datapoint_id=id
        )

    def _create(
        self, request: CreateDatapointRequest, *, project_id: Optional[str] = None
    ) -> CreateDatapointResponse:
        """The request ``create()`` sends."""
        if project_id is None:
            return datapoints_svc.createDatapointLegacy(self._api_config, data=request)
        return datapoints_svc.createDatapoint(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _create_async(
        self, request: CreateDatapointRequest, *, project_id: Optional[str] = None
    ) -> CreateDatapointResponse:
        """The request ``create_async()`` sends."""
        if project_id is None:
            return await datapoints_svc_async.createDatapointLegacy(
                self._api_config, data=request
            )
        return await datapoints_svc_async.createDatapoint(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _create_batch(
        self, request: BatchCreateDatapointsRequest, *, project_id: Optional[str] = None
    ) -> BatchCreateDatapointsResponse:
        """The request ``create_batch()`` sends."""
        if project_id is None:
            return datapoints_svc.batchCreateDatapointsLegacy(
                self._api_config, data=request
            )
        return datapoints_svc.batchCreateDatapoints(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _create_batch_async(
        self, request: BatchCreateDatapointsRequest, *, project_id: Optional[str] = None
    ) -> BatchCreateDatapointsResponse:
        """The request ``create_batch_async()`` sends."""
        if project_id is None:
            return await datapoints_svc_async.batchCreateDatapointsLegacy(
                self._api_config, data=request
            )
        return await datapoints_svc_async.batchCreateDatapoints(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _update(
        self,
        id: str,
        request: UpdateDatapointRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateDatapointResponse:
        """The request ``update()`` sends."""
        if project_id is None:
            return datapoints_svc.updateDatapointLegacy(
                self._api_config, datapoint_id=id, data=request
            )
        return datapoints_svc.updateDatapoint(
            self._data_plane_api_config,
            project_id=project_id,
            datapoint_id=id,
            data=request,
        )

    async def _update_async(
        self,
        id: str,
        request: UpdateDatapointRequest,
        *,
        project_id: Optional[str] = None,
    ) -> UpdateDatapointResponse:
        """The request ``update_async()`` sends."""
        if project_id is None:
            return await datapoints_svc_async.updateDatapointLegacy(
                self._api_config, datapoint_id=id, data=request
            )
        return await datapoints_svc_async.updateDatapoint(
            self._data_plane_api_config,
            project_id=project_id,
            datapoint_id=id,
            data=request,
        )

    def _delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatapointResponse:
        """The request ``delete()`` sends."""
        if project_id is None:
            return datapoints_svc.deleteDatapointLegacy(
                self._api_config, datapoint_id=id
            )
        return datapoints_svc.deleteDatapoint(
            self._data_plane_api_config, project_id=project_id, datapoint_id=id
        )

    async def _delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatapointResponse:
        """The request ``delete_async()`` sends."""
        if project_id is None:
            return await datapoints_svc_async.deleteDatapointLegacy(
                self._api_config, datapoint_id=id
            )
        return await datapoints_svc_async.deleteDatapoint(
            self._data_plane_api_config, project_id=project_id, datapoint_id=id
        )


class DatasetsAPI(BaseAPI):
    """Datasets API.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method, alias included, warns in its own name and then
    calls its private core, which sends the request and never warns. SDK code
    that reaches the operation calls the core, so the warning reaches only a
    caller who can pass ``project_id``.
    """

    # Sync methods
    def list(
        self,
        dataset_id: Optional[str] = None,
        name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatasetsResponse:
        """List datasets.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dataset_id: Optional dataset ID to fetch.
            name: Optional dataset name to filter by.
            project_id: The project whose datasets are listed. Omitting it lists
                the classic API key's datasets, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "list")
        return self._list(dataset_id, name, project_id=project_id)

    def create(
        self, request: CreateDatasetRequest, *, project_id: Optional[str] = None
    ) -> CreateDatasetResponse:
        """Create a dataset.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "create")
        return self._create(request, project_id=project_id)

    def update(
        self, request: UpdateDatasetRequest, *, project_id: Optional[str] = None
    ) -> UpdateDatasetResponse:
        """Update a dataset.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            request: The fields to update, with the dataset's ``dataset_id``.
            project_id: The project that owns the dataset. Omitting it updates
                it in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "update")
        return self._update(request, project_id=project_id)

    def delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatasetResponse:
        """Delete a dataset.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            id: The dataset to delete.
            project_id: The project that owns the dataset. Omitting it deletes
                it from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "delete")
        return self._delete(id, project_id=project_id)

    def add_datapoints(
        self,
        dataset_id: str,
        request: AddDatapointsToDatasetRequest,
        *,
        project_id: Optional[str] = None,
    ) -> AddDatapointsResponse:
        """Add datapoints to a dataset.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dataset_id: The unique identifier of the dataset to add datapoints to.
            request: The request containing data and mapping for the datapoints.
            project_id: The project that owns the dataset. Omitting it adds to
                the dataset in the classic API key's project, which is
                deprecated.

        Returns:
            AddDatapointsResponse with inserted status and datapoint IDs.
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "add_datapoints")
        return self._add_datapoints(dataset_id, request, project_id=project_id)

    def remove_datapoint(
        self,
        dataset_id: str,
        datapoint_id: str,
        *,
        project_id: Optional[str] = None,
    ) -> RemoveDatapointResponse:
        """Remove a datapoint from a dataset.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dataset_id: The unique identifier of the dataset.
            datapoint_id: The unique identifier of the datapoint to remove.
            project_id: The project that owns the dataset. Omitting it removes
                the datapoint from the dataset in the classic API key's
                project, which is deprecated.

        Returns:
            RemoveDatapointResponse with dereferenced status and message.
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "remove_datapoint")
        return self._remove_datapoint(dataset_id, datapoint_id, project_id=project_id)

    def set_version_label(
        self,
        dataset_id: str,
        version: int,
        label: Optional[str],
        *,
        project_id: str,
    ) -> PatchDatasetVersionResponse:
        """Set or clear the label of one dataset version.

        A label saves no new version and leaves the version's datapoints as
        they are.

        Accepted keys:
            Data plane fine-grained API key

        Args:
            dataset_id: The dataset that holds the version.
            version: The version to label.
            label: One line of 1-200 characters after trimming. ``None``
                clears the label.
            project_id: The project that owns the dataset.

        Returns:
            PatchDatasetVersionResponse with the labeled version.
        """
        api_config = self._data_plane_api_config
        path, body = _version_label_request(project_id, dataset_id, version, label)
        with httpx.Client(
            base_url=api_config.base_path,
            verify=api_config.verify,
            timeout=api_config.timeout,
        ) as client:
            response = client.request(
                "PATCH", path, headers=api_config.get_default_headers(), json=body
            )
        return _version_label_response(response)

    # Async methods
    async def list_async(
        self,
        dataset_id: Optional[str] = None,
        name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatasetsResponse:
        """List datasets asynchronously. See ``list()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "list_async")
        return await self._list_async(dataset_id, name, project_id=project_id)

    async def create_async(
        self, request: CreateDatasetRequest, *, project_id: Optional[str] = None
    ) -> CreateDatasetResponse:
        """Create a dataset asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "create_async")
        return await self._create_async(request, project_id=project_id)

    async def update_async(
        self, request: UpdateDatasetRequest, *, project_id: Optional[str] = None
    ) -> UpdateDatasetResponse:
        """Update a dataset asynchronously. See ``update()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "update_async")
        return await self._update_async(request, project_id=project_id)

    async def delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatasetResponse:
        """Delete a dataset asynchronously. See ``delete()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "delete_async")
        return await self._delete_async(id, project_id=project_id)

    async def add_datapoints_async(
        self,
        dataset_id: str,
        request: AddDatapointsToDatasetRequest,
        *,
        project_id: Optional[str] = None,
    ) -> AddDatapointsResponse:
        """Add datapoints to a dataset asynchronously. See ``add_datapoints()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "add_datapoints_async")
        return await self._add_datapoints_async(
            dataset_id, request, project_id=project_id
        )

    async def remove_datapoint_async(
        self,
        dataset_id: str,
        datapoint_id: str,
        *,
        project_id: Optional[str] = None,
    ) -> RemoveDatapointResponse:
        """Remove a datapoint from a dataset asynchronously. See ``remove_datapoint()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "remove_datapoint_async")
        return await self._remove_datapoint_async(
            dataset_id, datapoint_id, project_id=project_id
        )

    async def set_version_label_async(
        self,
        dataset_id: str,
        version: int,
        label: Optional[str],
        *,
        project_id: str,
    ) -> PatchDatasetVersionResponse:
        """Set or clear the label of one dataset version asynchronously. See ``set_version_label()``.

        Accepted keys:
            Data plane fine-grained API key
        """
        api_config = self._data_plane_api_config
        path, body = _version_label_request(project_id, dataset_id, version, label)
        async with httpx.AsyncClient(
            base_url=api_config.base_path,
            verify=api_config.verify,
            timeout=api_config.timeout,
        ) as client:
            response = await client.request(
                "PATCH", path, headers=api_config.get_default_headers(), json=body
            )
        return _version_label_response(response)

    # Backwards compatible aliases
    def get_dataset(
        self, id: str, *, project_id: Optional[str] = None
    ) -> GetDatasetsResponse:
        """Get a dataset by ID (backwards compatible alias).

        Sends the list request filtered to ``id``, because there is no
        single-dataset operation.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "get_dataset")
        return self._list(dataset_id=id, project_id=project_id)

    def create_dataset(
        self, request: CreateDatasetRequest, *, project_id: Optional[str] = None
    ) -> CreateDatasetResponse:
        """Create a dataset (backwards compatible alias for create()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "create_dataset")
        return self._create(request, project_id=project_id)

    def update_dataset(
        self, request: UpdateDatasetRequest, *, project_id: Optional[str] = None
    ) -> UpdateDatasetResponse:
        """Update a dataset (backwards compatible alias for update()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "update_dataset")
        return self._update(request, project_id=project_id)

    def delete_dataset(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatasetResponse:
        """Delete a dataset (backwards compatible alias for delete()).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "delete_dataset")
        return self._delete(id, project_id=project_id)

    def list_datasets(
        self,
        dataset_id: Optional[str] = None,
        name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatasetsResponse:
        """List datasets (backwards compatible alias).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("datasets", "list_datasets")
        return self._list(dataset_id, name, project_id=project_id)

    # ---- Cores: send the request, never warn ----

    def _list(
        self,
        dataset_id: Optional[str] = None,
        name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatasetsResponse:
        """The request ``list()`` sends."""
        if project_id is None:
            return datasets_svc.getDatasetsLegacy(
                self._api_config, dataset_id=dataset_id, name=name
            )
        return datasets_svc.getDatasets(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            name=name,
        )

    def _list_version_datapoints(
        self, project_id: str, dataset_id: str, version: int
    ) -> List[DatasetVersionDatapoint]:
        """Every datapoint the dataset held at ``version``, read page by page.

        Raises ``HTTPException`` with status 404 for a version the dataset has
        not reached, for every version on a data plane without dataset
        versioning, and for a key without ``project.datapoint.list``.
        """
        datapoints: List[DatasetVersionDatapoint] = []
        page = 1
        while True:
            response = datasets_svc.listDatasetVersionDatapoints(
                self._data_plane_api_config,
                project_id=project_id,
                dataset_id=dataset_id,
                dataset_version=version,
                page=page,
                limit=_VERSION_DATAPOINTS_PAGE_LIMIT,
            )
            datapoints.extend(response.data)
            if not response.pagination.has_next:
                return datapoints
            page += 1

    async def _list_async(
        self,
        dataset_id: Optional[str] = None,
        name: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetDatasetsResponse:
        """The request ``list_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.getDatasetsLegacy(
                self._api_config, dataset_id=dataset_id, name=name
            )
        return await datasets_svc_async.getDatasets(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            name=name,
        )

    def _create(
        self, request: CreateDatasetRequest, *, project_id: Optional[str] = None
    ) -> CreateDatasetResponse:
        """The request ``create()`` sends."""
        if project_id is None:
            return datasets_svc.createDatasetLegacy(self._api_config, data=request)
        return datasets_svc.createDataset(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _create_async(
        self, request: CreateDatasetRequest, *, project_id: Optional[str] = None
    ) -> CreateDatasetResponse:
        """The request ``create_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.createDatasetLegacy(
                self._api_config, data=request
            )
        return await datasets_svc_async.createDataset(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _update(
        self, request: UpdateDatasetRequest, *, project_id: Optional[str] = None
    ) -> UpdateDatasetResponse:
        """The request ``update()`` sends."""
        if project_id is None:
            return datasets_svc.updateDatasetBodyIdLegacy(
                self._api_config, data=request
            )
        dataset_id, body = _split_dataset_update(request)
        return datasets_svc.updateDataset(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            data=body,
        )

    async def _update_async(
        self, request: UpdateDatasetRequest, *, project_id: Optional[str] = None
    ) -> UpdateDatasetResponse:
        """The request ``update_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.updateDatasetBodyIdLegacy(
                self._api_config, data=request
            )
        dataset_id, body = _split_dataset_update(request)
        return await datasets_svc_async.updateDataset(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            data=body,
        )

    def _delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatasetResponse:
        """The request ``delete()`` sends."""
        if project_id is None:
            return datasets_svc.deleteDatasetQueryIdLegacy(
                self._api_config, dataset_id=id
            )
        return datasets_svc.deleteDataset(
            self._data_plane_api_config, project_id=project_id, dataset_id=id
        )

    async def _delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteDatasetResponse:
        """The request ``delete_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.deleteDatasetQueryIdLegacy(
                self._api_config, dataset_id=id
            )
        return await datasets_svc_async.deleteDataset(
            self._data_plane_api_config, project_id=project_id, dataset_id=id
        )

    def _add_datapoints(
        self,
        dataset_id: str,
        request: AddDatapointsToDatasetRequest,
        *,
        project_id: Optional[str] = None,
    ) -> AddDatapointsResponse:
        """The request ``add_datapoints()`` sends."""
        if project_id is None:
            return datasets_svc.addDatapointsLegacy(
                self._api_config, dataset_id=dataset_id, data=request
            )
        return datasets_svc.addDatapoints(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            data=request,
        )

    async def _add_datapoints_async(
        self,
        dataset_id: str,
        request: AddDatapointsToDatasetRequest,
        *,
        project_id: Optional[str] = None,
    ) -> AddDatapointsResponse:
        """The request ``add_datapoints_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.addDatapointsLegacy(
                self._api_config, dataset_id=dataset_id, data=request
            )
        return await datasets_svc_async.addDatapoints(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            data=request,
        )

    def _remove_datapoint(
        self,
        dataset_id: str,
        datapoint_id: str,
        *,
        project_id: Optional[str] = None,
    ) -> RemoveDatapointResponse:
        """The request ``remove_datapoint()`` sends."""
        if project_id is None:
            return datasets_svc.removeDatapointShortPathLegacy(
                self._api_config, dataset_id=dataset_id, datapoint_id=datapoint_id
            )
        return datasets_svc.removeDatapoint(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            datapoint_id=datapoint_id,
        )

    async def _remove_datapoint_async(
        self,
        dataset_id: str,
        datapoint_id: str,
        *,
        project_id: Optional[str] = None,
    ) -> RemoveDatapointResponse:
        """The request ``remove_datapoint_async()`` sends."""
        if project_id is None:
            return await datasets_svc_async.removeDatapointShortPathLegacy(
                self._api_config, dataset_id=dataset_id, datapoint_id=datapoint_id
            )
        return await datasets_svc_async.removeDatapoint(
            self._data_plane_api_config,
            project_id=project_id,
            dataset_id=dataset_id,
            datapoint_id=datapoint_id,
        )


class EventsAPI(BaseAPI):
    """Events API.

    Event reads and writes now go through Data Plane endpoints. Legacy helpers
    like list() and get_by_session_id() are retained for backward compatibility
    on top of export().

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method, alias included, warns in its own name and then
    calls its private core, which sends the request and never warns. SDK code
    that reaches the operation calls the core, so the warning reaches only a
    caller who can pass ``project_id``.
    """

    def __init__(
        self,
        api_config: APIConfig,
        ingestion_api_key: str = "",
        *,
        data_plane_api_key: str = "",
        retry_config: Optional[RetryConfig] = None,
    ) -> None:
        super().__init__(api_config, ingestion_api_key, data_plane_api_key)
        self._retry_config = RetryConfig.from_optional(retry_config)

    # Supported parameters for getEvents() method
    _GET_EVENTS_SUPPORTED_PARAMS = {
        "dateRange",
        "filters",
        "projections",
        "ignore_order",
        "limit",
        "page",
        "evaluation_id",
    }

    # Sync methods
    def list(
        self,
        query: Optional[Union[GetEventsQuery, Dict[str, Any]]] = None,
        *,
        data: Optional[Union[GetEventsQuery, Dict[str, Any]]] = None,
        project_id: Optional[str] = None,
    ) -> GetEventsResponse:
        """Get events via the legacy list helper.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            query: Query parameters as GetEventsQuery model or dict.
                   Fields applied: dateRange, filters, limit, page.
                   projections, ignore_order and evaluation_id are accepted
                   and not applied.
            data: Backwards compatible alias for query.
            project_id: The project to read events from. Without it, the call
                reads the classic key's project, which is deprecated.

        Returns:
            GetEventsResponse with matching events
        """
        if project_id is None:
            _warn_call_without_project_id("events", "list")
        # Support the legacy `data=` keyword while keeping the canonical `query=`
        # interface aligned with the current wrapper signature.
        payload = data if data is not None else query
        if payload is None:
            raise ValueError("EventsAPI.list requires query or data")

        # Convert to dict if Pydantic model
        if hasattr(payload, "model_dump"):
            payload_data = payload.model_dump(exclude_none=True)
        else:
            payload_data = payload

        filtered_data = {
            k: v
            for k, v in payload_data.items()
            if k in self._GET_EVENTS_SUPPORTED_PARAMS
        }
        # evaluation_id and ignore_order are accepted and not sent, with or
        # without project_id, so a query returns the same events on both
        # paths. Sending them changes what an existing call returns.
        export_response = self._export(
            filters=filtered_data.get("filters"),
            date_range=filtered_data.get("dateRange"),
            projections=filtered_data.get("projections"),
            limit=filtered_data.get("limit", 1000),
            page=filtered_data.get("page", 1),
            project_id=project_id,
        )
        return GetEventsResponse(
            events=export_response.events,
            totalEvents=export_response.total_events,
        )

    @deprecated(
        "events.get_by_session_id() is deprecated; use events.export() with a "
        "session_id filter instead.",
        category=None,
    )
    def get_by_session_id(
        self,
        session_id: str,
        project: Optional[str] = None,
        *,
        limit: int = 1000,
    ) -> EventExportResponse:
        """Get events by session ID using the Data Plane export endpoint.

        Deprecated: this compatibility helper wraps export() with a session_id
        filter. New code should call events.export() directly.
        Events are returned sorted by start_time in chronological order.

        Accepted keys:
            Classic API key (deprecated). It takes no ``project_id``, so it
            cannot use a data plane API key. ``export()`` can.

        Args:
            session_id: The session ID to fetch events for.
            project: Project name associated with the events. Deprecated in v1.0
                and will be removed in v2.0. The project comes from the API
                key.
            limit: Maximum number of events to return (default 1000).

        Returns:
            EventExportResponse with events for the session, sorted by start_time.

        Example::

            response = client.events.export(
                filters=[
                    EventFilter(
                        field="session_id",
                        operator="is",
                        value="abc-123",
                        type="string",
                    )
                ],
                project_id="your-project-id",
            )
            for event in response.events:
                print(event.event_name)
        """
        logger.debug(
            "get_by_session_id called: session_id=%s limit=%d",
            session_id,
            limit,
        )
        # The timestamp wrapper BaseAPI puts around every public method is a
        # frame between this method and its caller.
        warnings.warn(
            "events.get_by_session_id() is deprecated and kept for backward "
            "compatibility only. Use events.export() with a session_id filter "
            "instead.",
            DeprecationWarning,
            stacklevel=3,
        )
        if project is not None:
            warnings.warn(
                "The 'project' parameter is deprecated and will be removed in v2.0. "
                "The project comes from the API key.",
                DeprecationWarning,
                stacklevel=3,
            )

        self._require_classic_api_key(
            "events.get_by_session_id", "events.export() with project_id"
        )
        result = self._export(
            project=project,
            filters=[
                EventFilter(
                    field="session_id",
                    operator="is",
                    value=session_id,
                    type="string",
                )
            ],
            limit=limit,
            sort_by_time=True,
        )
        logger.debug(
            "get_by_session_id result: session_id=%s events=%d total=%d",
            session_id,
            len(result.events),
            result.total_events,
        )
        return result

    def create(self, request: PostEventRequest) -> PostEventResponse:
        """Create an event.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return events_svc.createEventLegacy(self._ingestion_api_config, data=request)

    def update(self, data: UpdateEventRequest) -> None:
        """Update an event.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return events_svc.updateEventLegacy(self._ingestion_api_config, data=data)

    def create_batch(self, data: PostEventBatchRequest) -> PostEventBatchResponse:
        """Create events in batch.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return events_svc.createEventBatchLegacy(self._ingestion_api_config, data=data)

    def export(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        _sort_by_time: bool = False,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Export events.

        This is the primary method for retrieving events from HoneyHive. It
        supports filtering by session_id, event_type, and other fields.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            filters: List of EventFilter objects or dicts with filter criteria.
                Each filter should have: field, operator, value, type.
            date_range: Optional date range filter with '$gte' and '$lte' keys.
                Each value is an ISO 8601 UTC timestamp that ends in ``Z``.
            projections: Ignored by the server. Kept so that a call that
                passes it still runs.
            limit: Maximum number of results (default 1000, capped at 1000).
            page: Page number for pagination (default 1).
            _sort_by_time: Internal flag to sort events by start_time (default False).
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.

        Returns:
            EventExportResponse with events list and total_events count.

        Raises:
            MissingApiKeyError: With ``project_id``, no data plane API key is
                configured. Without it, no classic API key is. Nothing has
                been sent.

        Example::

            from honeyhive.models import EventFilter

            # Export events for a session
            response = client.events.export(
                filters=[
                    EventFilter(
                        field="session_id",
                        operator="is",
                        value="abc-123",
                        type="string"
                    )
                ],
                limit=100,
                project_id="your-project-id",
            )

            for event in response.events:
                print(event.event_name)

            # Export with date range
            response = client.events.export(
                filters=[],
                date_range={
                    "$gte": "2024-01-01T00:00:00Z",
                    "$lte": "2024-01-31T23:59:59Z"
                },
                project_id="your-project-id",
            )
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "export")
        return self._export(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            sort_by_time=_sort_by_time,
            project_id=project_id,
        )

    # ---- Cores: send the request, never warn ----

    def _export_request(
        self,
        *,
        project: Optional[str],
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]],
        date_range: Any,
        projections: Optional[List[str]],
        limit: Any,
        page: Any,
        project_id: Optional[str],
    ) -> Tuple[APIConfig, str, Dict[str, Any]]:
        """The configuration, path and body an export is sent with.

        With ``project_id`` they are the project-scoped search's and the data
        plane key. Without it they are the older export operation's and the
        project key.

        Raises:
            MissingApiKeyError: The key the request takes is not configured.
        """
        filters_data: List[Dict[str, Any]] = []
        for f in filters or []:
            if isinstance(f, EventFilter):
                filters_data.append(f.to_dict())
            elif isinstance(f, dict):
                filters_data.append(f)

        if project_id is not None:
            return (
                self._data_plane_api_config,
                f"/v1/projects/{project_id}/events/search",
                _scoped_search_body(filters_data, date_range, limit, page),
            )

        request_body: Dict[str, Any] = {
            "filters": filters_data,
            "limit": limit,
            "page": page,
        }
        if project is not None:
            request_body["project"] = project
        if date_range:
            request_body["dateRange"] = date_range
        if projections:
            request_body["projections"] = projections
        return self._api_config, "/v1/events/export", request_body

    def _export_response(
        self, data: Dict[str, Any], *, sort_by_time: bool
    ) -> EventExportResponse:
        """The response of either export request as the public methods return it."""
        events = data.get("events", [])
        total_events = data.get("totalEvents", data.get("count", 0))
        logger.debug(
            "export result: %d events, total_events=%d", len(events), total_events
        )
        if sort_by_time and events:
            events = self._sort_events_by_time(events)
        return EventExportResponse(events=events, total_events=total_events)

    def _export(
        self,
        *,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        date_range: Any = None,
        projections: Optional[List[str]] = None,
        limit: Any = 1000,
        page: Any = 1,
        sort_by_time: bool = False,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Export events. ``export()`` documents the arguments."""
        api_config, path, request_body = self._export_request(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )
        headers = api_config.get_default_headers()
        logger.debug(
            "export request: POST %s%s limit=%s page=%s",
            api_config.base_path,
            path,
            request_body["limit"],
            request_body["page"],
        )

        # The generated functions apply the client's default timeout and never
        # retry, and a large export outlasts that timeout. This request retries
        # 408/429/500/502/503/504 and transport timeouts, on the budget from
        # HoneyHive(retry_config=...) or HH_MAX_RETRIES.
        with httpx.Client(
            base_url=api_config.base_path,
            verify=api_config.verify,
            timeout=EXPORT_TIMEOUT,
        ) as client:
            response = self._retry_config.execute(
                lambda: client.request(
                    "POST", path, headers=headers, json=request_body
                ),
                operation="export()",
            )
        return self._export_response(response.json(), sort_by_time=sort_by_time)

    def _sort_events_by_time(
        self, events: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Sort events by start_time in chronological order.

        Args:
            events: List of event dictionaries.

        Returns:
            Sorted list of events by start_time.
        """

        def get_start_time(event: Dict[str, Any]) -> float:
            """Extract start_time from event, handling various formats."""
            # Try different possible field names for start time
            start_time = (
                event.get("start_time")
                or event.get("startTime")
                or event.get("created_at")
            )
            if start_time is None:
                return 0.0
            # Handle both numeric timestamps and ISO string formats
            if isinstance(start_time, (int, float)):
                return float(start_time)
            if isinstance(start_time, str):
                try:
                    from datetime import datetime

                    # Try ISO format parsing
                    if "T" in start_time:
                        dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
                        return dt.timestamp()
                except (ValueError, TypeError):
                    pass
            return 0.0

        return sorted(events, key=get_start_time)

    # Async methods
    async def list_async(
        self,
        query: Union[GetEventsQuery, Dict[str, Any]],
        *,
        project_id: Optional[str] = None,
    ) -> GetEventsResponse:
        """Get events asynchronously via the legacy list helper.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            query: Query parameters as GetEventsQuery model or dict.
            project_id: The project to read events from. Without it, the call
                reads the classic key's project, which is deprecated.

        Returns:
            GetEventsResponse with matching events
        """
        if project_id is None:
            _warn_call_without_project_id("events", "list_async")
        # Convert to dict if Pydantic model
        if hasattr(query, "model_dump"):
            data = query.model_dump(exclude_none=True)
        else:
            data = query

        filtered_data = {
            k: v for k, v in data.items() if k in self._GET_EVENTS_SUPPORTED_PARAMS
        }
        # evaluation_id and ignore_order are accepted and not sent, with or
        # without project_id, so a query returns the same events on both
        # paths. Sending them changes what an existing call returns.
        export_response = await self._export_async(
            filters=filtered_data.get("filters"),
            date_range=filtered_data.get("dateRange"),
            projections=filtered_data.get("projections"),
            limit=filtered_data.get("limit", 1000),
            page=filtered_data.get("page", 1),
            project_id=project_id,
        )
        return GetEventsResponse(
            events=export_response.events,
            totalEvents=export_response.total_events,
        )

    @deprecated(
        "events.get_by_session_id_async() is deprecated; use "
        "events.export_async() with a session_id filter instead.",
        category=None,
    )
    async def get_by_session_id_async(
        self,
        session_id: str,
        project: Optional[str] = None,
        *,
        limit: int = 1000,
    ) -> EventExportResponse:
        """Get events by session ID asynchronously using the Data Plane export endpoint.

        Deprecated: this compatibility helper wraps export_async() with a
        session_id filter. New code should call events.export_async() directly.
        Events are returned sorted by start_time in chronological order.

        Accepted keys:
            Classic API key (deprecated). It takes no ``project_id``, so it
            cannot use a data plane API key. ``export_async()`` can.

        Args:
            session_id: The session ID to fetch events for.
            project: Project name associated with the events. Deprecated in v1.0
                and will be removed in v2.0. The project comes from the API
                key.
            limit: Maximum number of events to return (default 1000).

        Returns:
            EventExportResponse with events for the session, sorted by start_time.
        """
        logger.debug(
            "get_by_session_id_async called: session_id=%s limit=%d",
            session_id,
            limit,
        )
        # The timestamp wrapper BaseAPI puts around every public method is a
        # frame between this method and its caller.
        warnings.warn(
            "events.get_by_session_id_async() is deprecated and kept for backward "
            "compatibility only. Use events.export_async() with a session_id "
            "filter instead.",
            DeprecationWarning,
            stacklevel=3,
        )
        if project is not None:
            warnings.warn(
                "The 'project' parameter is deprecated and will be removed in v2.0. "
                "The project comes from the API key.",
                DeprecationWarning,
                stacklevel=3,
            )

        self._require_classic_api_key(
            "events.get_by_session_id_async", "events.export_async() with project_id"
        )
        result = await self._export_async(
            project=project,
            filters=[
                EventFilter(
                    field="session_id",
                    operator="is",
                    value=session_id,
                    type="string",
                )
            ],
            limit=limit,
            sort_by_time=True,
        )
        logger.debug(
            "get_by_session_id_async result: session_id=%s events=%d total=%d",
            session_id,
            len(result.events),
            result.total_events,
        )
        return result

    async def create_async(self, request: PostEventRequest) -> PostEventResponse:
        """Create an event asynchronously.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return await events_svc_async.createEventLegacy(
            self._ingestion_api_config, data=request
        )

    async def update_async(self, data: UpdateEventRequest) -> None:
        """Update an event asynchronously.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return await events_svc_async.updateEventLegacy(
            self._ingestion_api_config, data=data
        )

    async def create_batch_async(
        self, data: PostEventBatchRequest
    ) -> PostEventBatchResponse:
        """Create events in batch asynchronously.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return await events_svc_async.createEventBatchLegacy(
            self._ingestion_api_config, data=data
        )

    async def export_async(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        _sort_by_time: bool = False,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Export events asynchronously.

        Async version of export(). See export() for full documentation.

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            filters: List of EventFilter objects or dicts with filter criteria.
            date_range: Optional date range filter with '$gte' and '$lte' keys.
                Each value is an ISO 8601 UTC timestamp that ends in ``Z``.
            projections: Ignored by the server. Kept so that a call that
                passes it still runs.
            limit: Maximum number of results (default 1000, capped at 1000).
            page: Page number for pagination (default 1).
            _sort_by_time: Internal flag to sort events by start_time (default False).
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.

        Returns:
            EventExportResponse with events list and total_events count.

        Raises:
            MissingApiKeyError: With ``project_id``, no data plane API key is
                configured. Without it, no classic API key is. Nothing has
                been sent.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "export_async")
        return await self._export_async(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            sort_by_time=_sort_by_time,
            project_id=project_id,
        )

    async def _export_async(
        self,
        *,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        date_range: Any = None,
        projections: Optional[List[str]] = None,
        limit: Any = 1000,
        page: Any = 1,
        sort_by_time: bool = False,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Export events asynchronously, as ``_export`` does."""
        api_config, path, request_body = self._export_request(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )
        headers = api_config.get_default_headers()
        logger.debug(
            "export_async request: POST %s%s limit=%s page=%s",
            api_config.base_path,
            path,
            request_body["limit"],
            request_body["page"],
        )

        async with httpx.AsyncClient(
            base_url=api_config.base_path,
            verify=api_config.verify,
            timeout=EXPORT_TIMEOUT,
        ) as client:
            response = await self._retry_config.execute_async(
                lambda: client.request(
                    "POST", path, headers=headers, json=request_body
                ),
                operation="export_async()",
            )
        return self._export_response(response.json(), sort_by_time=sort_by_time)

    # Backwards compatible aliases
    def create_event(self, request: PostEventRequest) -> PostEventResponse:
        """Create an event (backwards compatible alias for create()).

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return self.create(request)

    def update_event(self, data: Union[UpdateEventRequest, Dict[str, Any]]) -> None:
        """Update an event (backwards compatible alias for update()).

        Accepts the request model or the equivalent dict. A dict is validated
        into the model, because ``update()`` sends a model.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        if not isinstance(data, UpdateEventRequest):
            data = UpdateEventRequest.model_validate(data)
        return self.update(data)

    def list_events(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """List events via export endpoint (backwards compatible alias).

        This is a backwards compatible alias for export().

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            filters: List of EventFilter objects or dicts.
            date_range: Optional date range filter.
            projections: Ignored by the server.
            limit: Maximum number of results (default 1000, capped at 1000).
            page: Page number (default 1).
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.

        Returns:
            EventExportResponse with events and total count.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "list_events")
        return self._export(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )

    def get_events(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Get events via export endpoint (backwards compatible alias).

        This is a backwards compatible alias for export().

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            filters: List of EventFilter objects or dicts.
            date_range: Optional date range filter.
            projections: Ignored by the server.
            limit: Maximum number of results (default 1000, capped at 1000).
            page: Page number (default 1).
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.

        Returns:
            EventExportResponse with events and total count.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "get_events")
        return self._export(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )

    async def list_events_async(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """List events asynchronously (backwards compatible alias for export_async).

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "list_events_async")
        return await self._export_async(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )

    async def get_events_async(
        self,
        project: Optional[str] = None,
        filters: Optional[List[Union[EventFilter, Dict[str, Any]]]] = None,
        *,
        date_range: Optional[Dict[str, str]] = None,
        projections: Optional[List[str]] = None,
        limit: int = 1000,
        page: int = 1,
        project_id: Optional[str] = None,
    ) -> EventExportResponse:
        """Get events asynchronously (backwards compatible alias for export_async).

        Accepted keys:
            Data plane fine-grained API key with ``project.event.get``, with
            ``project_id``; Classic API key without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated in v1.0 and will be removed in v2.0.
                ``project_id`` names the project.
            project_id: The project to export events from. Without it, the
                call reads the classic key's project, which is deprecated.
        """
        if project is not None:
            _warn_ignored_project_argument()
        if project_id is None:
            _warn_call_without_project_id("events", "get_events_async")
        return await self._export_async(
            project=project,
            filters=filters,
            date_range=date_range,
            projections=projections,
            limit=limit,
            page=page,
            project_id=project_id,
        )


class ExperimentsAPI(BaseAPI):
    """Experiments API.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method warns in its own name and then calls its private
    core, which sends the request and never warns. SDK code that reaches the
    operation calls the core, so the warning reaches only a caller who can pass
    ``project_id``.
    """

    # Sync methods
    def get_schema(
        self,
        dateRange: Optional[Any] = None,
        evaluation_id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetEventsSchemaResponse:
        """Get the events schema across a project's experiment runs, or of one run.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dateRange: Filter by date range (string or dict with $gte/$lte).
            evaluation_id: Filter by evaluation/run ID: the schema covers that
                one run.
            project_id: The project whose runs the schema covers. Omitting it
                reads the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_schema")
        return self._get_schema(dateRange, evaluation_id, project_id=project_id)

    def _get_schema(
        self,
        dateRange: Optional[Any] = None,
        evaluation_id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetEventsSchemaResponse:
        if project_id is None:
            return events_svc.getEventsSchemaLegacy(
                self._api_config, dateRange=dateRange, evaluation_id=evaluation_id
            )
        if evaluation_id is not None:
            return experiments_svc.getRunSchema(
                self._data_plane_api_config,
                project_id=project_id,
                run_id=evaluation_id,
                dateRange=dateRange,
            )
        return experiments_svc.getRunsSchema(
            self._data_plane_api_config, project_id=project_id, dateRange=dateRange
        )

    def list_runs(
        self,
        dataset_id: Optional[str] = None,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        run_ids: Optional[List[str]] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
        dateRange: Optional[Any] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentRunsResponse:
        """List experiment runs.

        When run_ids exceeds QUERY_BATCH_SIZE, requests are automatically
        batched to stay within URL length limits and the results are merged.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dataset_id: Filter by dataset ID.
            page: Page number for pagination.
            limit: Number of results per page.
            run_ids: Filter by specific run IDs.
            name: Filter by run name.
            status: Filter by run status.
            dateRange: Filter by date range.
            sort_by: Sort by field.
            sort_order: Sort order (asc/desc).
            project_id: The project whose runs are listed. Omitting it lists the
                classic API key's runs, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "list_runs")
        return self._list_runs(
            dataset_id=dataset_id,
            page=page,
            limit=limit,
            run_ids=run_ids,
            name=name,
            status=status,
            dateRange=dateRange,
            sort_by=sort_by,
            sort_order=sort_order,
            project_id=project_id,
        )

    def _batched_list_runs(
        self,
        send: Callable[..., GetExperimentRunsResponse],
        *,
        run_ids: List[str],
        **kwargs: Any,
    ) -> GetExperimentRunsResponse:
        """Fetch runs in batches through ``send`` and merge the responses."""
        # Pagination doesn't apply when batching by IDs — each batch must
        # return all matching runs for its chunk.
        kwargs.pop("page", None)
        kwargs.pop("limit", None)

        all_evaluations: List[Any] = []
        all_metrics: List[str] = []
        total = 0
        total_unfiltered = 0

        batches = _chunk_list(run_ids, QUERY_BATCH_SIZE)
        for i, batch in enumerate(batches):
            try:
                resp = send(run_ids=batch, **kwargs)
            except Exception:
                logger.warning(
                    "Batch %d/%d failed (%d run IDs)",
                    i + 1,
                    len(batches),
                    len(batch),
                )
                raise
            all_evaluations.extend(resp.evaluations)
            all_metrics.extend(resp.metrics)
            total += resp.pagination.total
            total_unfiltered += resp.pagination.total_unfiltered

        return GetExperimentRunsResponse.model_construct(
            evaluations=all_evaluations,
            metrics=list(dict.fromkeys(all_metrics)),  # deduplicate, preserve order
            pagination=Pagination(
                page=1,
                limit=total,
                total=total,
                total_unfiltered=total_unfiltered,
                total_pages=1,
                has_next=False,
                has_prev=False,
            ),
        )

    def get_run(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> GetExperimentRunResponse:
        """Get an experiment run by ID.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The run to get.
            project_id: The project the run is read from. Omitting it reads
                from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_run")
        return self._get_run(run_id, project_id=project_id)

    def get_run_metrics(
        self,
        run_id: str,
        dateRange: Optional[str] = None,
        filters: Optional[Union[str, List[Dict[str, Any]]]] = None,
        *,
        project_id: Optional[str] = None,
    ) -> _GetExperimentRunMetricsResponse:
        """Get the event metrics of an experiment run.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The run whose event metrics are read.
            dateRange: Date range filter as a JSON string.
            filters: Filters to apply, as a JSON string or a list of filter
                objects.
            project_id: The project that holds the run. Omitting it reads from
                the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_run_metrics")
        return self._get_run_metrics(run_id, dateRange, filters, project_id=project_id)

    def create_run(
        self, request: PostExperimentRunRequest, *, project_id: Optional[str] = None
    ) -> PostExperimentRunResponse:
        """Create an experiment run.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            request: The run to create.
            project_id: The project the run is created in. Omitting it creates
                it in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "create_run")
        return self._create_run(request, project_id=project_id)

    def update_run(
        self,
        run_id: str,
        request: PutExperimentRunRequest,
        *,
        project_id: Optional[str] = None,
    ) -> PutExperimentRunResponse:
        """Update an experiment run.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The run to update.
            request: The fields to update.
            project_id: The project that holds the run. Omitting it updates the
                run in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "update_run")
        return self._update_run(run_id, request, project_id=project_id)

    def delete_run(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> DeleteExperimentRunResponse:
        """Delete an experiment run.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The run to delete.
            project_id: The project that holds the run. Omitting it deletes the
                run in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "delete_run")
        return self._delete_run(run_id, project_id=project_id)

    # Async methods
    async def get_schema_async(
        self,
        dateRange: Optional[Any] = None,
        evaluation_id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetEventsSchemaResponse:
        """Get the events schema across a project's experiment runs, or of one run, asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            dateRange: Filter by date range (string or dict with $gte/$lte).
            evaluation_id: Filter by evaluation/run ID: the schema covers that
                one run.
            project_id: The project whose runs the schema covers. Omitting it
                reads the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_schema_async")
        return await self._get_schema_async(
            dateRange, evaluation_id, project_id=project_id
        )

    async def _get_schema_async(
        self,
        dateRange: Optional[Any] = None,
        evaluation_id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetEventsSchemaResponse:
        if project_id is None:
            return await events_svc_async.getEventsSchemaLegacy(
                self._api_config, dateRange=dateRange, evaluation_id=evaluation_id
            )
        if evaluation_id is not None:
            return await experiments_svc_async.getRunSchema(
                self._data_plane_api_config,
                project_id=project_id,
                run_id=evaluation_id,
                dateRange=dateRange,
            )
        return await experiments_svc_async.getRunsSchema(
            self._data_plane_api_config, project_id=project_id, dateRange=dateRange
        )

    async def list_runs_async(
        self,
        dataset_id: Optional[str] = None,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        run_ids: Optional[List[str]] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
        dateRange: Optional[Any] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentRunsResponse:
        """List experiment runs asynchronously. See ``list_runs()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "list_runs_async")
        return await self._list_runs_async(
            dataset_id=dataset_id,
            page=page,
            limit=limit,
            run_ids=run_ids,
            name=name,
            status=status,
            dateRange=dateRange,
            sort_by=sort_by,
            sort_order=sort_order,
            project_id=project_id,
        )

    async def _batched_list_runs_async(
        self,
        send: Callable[..., Awaitable[GetExperimentRunsResponse]],
        *,
        run_ids: List[str],
        **kwargs: Any,
    ) -> GetExperimentRunsResponse:
        """Fetch runs in batches (async, parallel) through ``send`` and merge the responses."""
        # Strip pagination params — each batch fetches its full slice.
        kwargs.pop("page", None)
        kwargs.pop("limit", None)

        batches = _chunk_list(run_ids, QUERY_BATCH_SIZE)
        resps = await asyncio.gather(
            *(send(run_ids=batch, **kwargs) for batch in batches)
        )

        all_evaluations: List[Any] = []
        all_metrics: List[str] = []
        total = 0
        total_unfiltered = 0
        for resp in resps:
            all_evaluations.extend(resp.evaluations)
            all_metrics.extend(resp.metrics)
            total += resp.pagination.total
            total_unfiltered += resp.pagination.total_unfiltered

        return GetExperimentRunsResponse.model_construct(
            evaluations=all_evaluations,
            metrics=list(dict.fromkeys(all_metrics)),  # deduplicate, preserve order
            pagination=Pagination(
                page=1,
                limit=total,
                total=total,
                total_unfiltered=total_unfiltered,
                total_pages=1,
                has_next=False,
                has_prev=False,
            ),
        )

    async def get_run_metrics_async(
        self,
        run_id: str,
        dateRange: Optional[str] = None,
        filters: Optional[Union[str, List[Dict[str, Any]]]] = None,
        *,
        project_id: Optional[str] = None,
    ) -> _GetExperimentRunMetricsResponse:
        """Get the event metrics of an experiment run asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The run whose event metrics are read.
            dateRange: Date range filter as a JSON string.
            filters: Filters to apply, as a JSON string or a list of filter
                objects.
            project_id: The project that holds the run. Omitting it reads from
                the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_run_metrics_async")
        return await self._get_run_metrics_async(
            run_id, dateRange, filters, project_id=project_id
        )

    async def get_run_async(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> GetExperimentRunResponse:
        """Get an experiment run by ID asynchronously. See ``get_run()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_run_async")
        return await self._get_run_async(run_id, project_id=project_id)

    async def create_run_async(
        self, request: PostExperimentRunRequest, *, project_id: Optional[str] = None
    ) -> PostExperimentRunResponse:
        """Create an experiment run asynchronously. See ``create_run()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "create_run_async")
        return await self._create_run_async(request, project_id=project_id)

    async def update_run_async(
        self,
        run_id: str,
        request: PutExperimentRunRequest,
        *,
        project_id: Optional[str] = None,
    ) -> PutExperimentRunResponse:
        """Update an experiment run asynchronously. See ``update_run()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "update_run_async")
        return await self._update_run_async(run_id, request, project_id=project_id)

    async def delete_run_async(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> DeleteExperimentRunResponse:
        """Delete an experiment run asynchronously. See ``delete_run()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "delete_run_async")
        return await self._delete_run_async(run_id, project_id=project_id)

    def get_result(
        self,
        run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get experiment run result.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            run_id: The experiment run ID.
            aggregate_function: Aggregation function to apply. With
                ``project_id`` it must be one of ``average``, ``min``, ``max``,
                ``median``, ``p90``, ``p95``, ``p99``, ``sum`` or ``count``;
                any other value answers 400. Without ``project_id`` an
                unknown value falls back to ``average``.
            filters: Optional filters to apply.
            project_id: The project that holds the run. Omitting it reads the
                classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_result")
        return self._get_result(
            run_id, aggregate_function, filters, project_id=project_id
        )

    def _get_result(
        self,
        run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if project_id is None:
            result = experiments_svc.getExperimentResultLegacy(
                self._api_config,
                run_id=run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        else:
            result = experiments_svc.getExperimentSummary(
                self._data_plane_api_config,
                project_id=project_id,
                run_id=run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        # GetExperimentRunResultResponse is a pass-through dict model
        return result.model_dump() if hasattr(result, "model_dump") else dict(result)

    def compare_runs(
        self,
        new_run_id: str,
        old_run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compare two experiment runs.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            new_run_id: The new run ID to compare.
            old_run_id: The old run ID to compare against.
            aggregate_function: Aggregation function to apply.
            filters: Optional filters to apply.
            project_id: The project that holds both runs. Omitting it compares
                runs in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "compare_runs")
        return self._compare_runs(
            new_run_id,
            old_run_id,
            aggregate_function,
            filters,
            project_id=project_id,
        )

    async def get_result_async(
        self,
        run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get experiment run result asynchronously. See ``get_result()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_result_async")
        return await self._get_result_async(
            run_id, aggregate_function, filters, project_id=project_id
        )

    async def _get_result_async(
        self,
        run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if project_id is None:
            result = await experiments_svc_async.getExperimentResultLegacy(
                self._api_config,
                run_id=run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        else:
            result = await experiments_svc_async.getExperimentSummary(
                self._data_plane_api_config,
                project_id=project_id,
                run_id=run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        return result.model_dump() if hasattr(result, "model_dump") else dict(result)

    async def compare_runs_async(
        self,
        new_run_id: str,
        old_run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compare two experiment runs asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            new_run_id: The new run ID to compare.
            old_run_id: The old run ID to compare against.
            aggregate_function: Aggregation function to apply.
            filters: Optional filters to apply.
            project_id: The project that holds both runs. Omitting it compares
                runs in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "compare_runs_async")
        return await self._compare_runs_async(
            new_run_id,
            old_run_id,
            aggregate_function,
            filters,
            project_id=project_id,
        )

    # Aliases for backwards compatibility (evaluations naming)
    def get_run_result(
        self,
        run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get experiment run result (alias for get_result).

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "get_run_result")
        return self._get_result(
            run_id, aggregate_function, filters, project_id=project_id
        )

    def compare_run_events(
        self,
        new_run_id: str,
        old_run_id: str,
        event_name: Optional[str] = None,
        event_type: Optional[str] = None,
        filter: Optional[Any] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentCompareEventsResponse:
        """Compare events between two experiment runs.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            new_run_id: The new run ID to compare.
            old_run_id: The old run ID to compare against.
            event_name: Filter by event name.
            event_type: Filter by event type.
            filter: Additional filter criteria.
            limit: Maximum number of results.
            page: Page number for pagination.
            project_id: The project that holds both runs. Omitting it reads the
                classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "compare_run_events")
        return self._compare_run_events(
            new_run_id,
            old_run_id,
            event_name,
            event_type,
            filter,
            limit,
            page,
            project_id=project_id,
        )

    def _compare_run_events(
        self,
        new_run_id: str,
        old_run_id: str,
        event_name: Optional[str] = None,
        event_type: Optional[str] = None,
        filter: Optional[Any] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentCompareEventsResponse:
        """The request ``compare_run_events()`` sends."""
        if project_id is None:
            return experiments_svc.getExperimentCompareEventsQueryIdLegacy(
                self._api_config,
                run_id_1=new_run_id,
                run_id_2=old_run_id,
                event_name=event_name,
                event_type=event_type,
                filter=filter,
                limit=limit,
                page=page,
            )
        return experiments_svc.getExperimentCompareEvents(
            self._data_plane_api_config,
            project_id=project_id,
            new_run_id=new_run_id,
            old_run_id=old_run_id,
            event_name=event_name,
            event_type=event_type,
            filter=filter,
            limit=limit,
            page=page,
        )

    async def compare_run_events_async(
        self,
        new_run_id: str,
        old_run_id: str,
        event_name: Optional[str] = None,
        event_type: Optional[str] = None,
        filter: Optional[Any] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentCompareEventsResponse:
        """Compare events between two experiment runs asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            new_run_id: The new run ID to compare.
            old_run_id: The old run ID to compare against.
            event_name: Filter by event name.
            event_type: Filter by event type.
            filter: Additional filter criteria.
            limit: Maximum number of results.
            page: Page number for pagination.
            project_id: The project that holds both runs. Omitting it reads the
                classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("experiments", "compare_run_events_async")
        return await self._compare_run_events_async(
            new_run_id,
            old_run_id,
            event_name,
            event_type,
            filter,
            limit,
            page,
            project_id=project_id,
        )

    async def _compare_run_events_async(
        self,
        new_run_id: str,
        old_run_id: str,
        event_name: Optional[str] = None,
        event_type: Optional[str] = None,
        filter: Optional[Any] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentCompareEventsResponse:
        """The request ``compare_run_events_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.getExperimentCompareEventsQueryIdLegacy(
                self._api_config,
                run_id_1=new_run_id,
                run_id_2=old_run_id,
                event_name=event_name,
                event_type=event_type,
                filter=filter,
                limit=limit,
                page=page,
            )
        return await experiments_svc_async.getExperimentCompareEvents(
            self._data_plane_api_config,
            project_id=project_id,
            new_run_id=new_run_id,
            old_run_id=old_run_id,
            event_name=event_name,
            event_type=event_type,
            filter=filter,
            limit=limit,
            page=page,
        )

    def _get_run_metrics(
        self,
        run_id: str,
        dateRange: Optional[str] = None,
        filters: Optional[Union[str, List[Dict[str, Any]]]] = None,
        *,
        project_id: Optional[str] = None,
    ) -> _GetExperimentRunMetricsResponse:
        """The request ``get_run_metrics()`` sends."""
        if project_id is None:
            return experiments_svc.getExperimentRunMetricsLegacy(
                self._api_config, run_id=run_id, dateRange=dateRange, filters=filters
            )
        return experiments_svc.getExperimentRunMetrics(
            self._data_plane_api_config,
            project_id=project_id,
            run_id=run_id,
            dateRange=dateRange,
            filters=filters,
        )

    def _get_run(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> GetExperimentRunResponse:
        """The request ``get_run()`` sends."""
        if project_id is None:
            return experiments_svc.getRunLegacy(self._api_config, run_id=run_id)
        return experiments_svc.getRun(
            self._data_plane_api_config, project_id=project_id, run_id=run_id
        )

    async def _get_run_metrics_async(
        self,
        run_id: str,
        dateRange: Optional[str] = None,
        filters: Optional[Union[str, List[Dict[str, Any]]]] = None,
        *,
        project_id: Optional[str] = None,
    ) -> _GetExperimentRunMetricsResponse:
        """The request ``get_run_metrics_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.getExperimentRunMetricsLegacy(
                self._api_config, run_id=run_id, dateRange=dateRange, filters=filters
            )
        return await experiments_svc_async.getExperimentRunMetrics(
            self._data_plane_api_config,
            project_id=project_id,
            run_id=run_id,
            dateRange=dateRange,
            filters=filters,
        )

    async def _get_run_async(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> GetExperimentRunResponse:
        """The request ``get_run_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.getRunLegacy(
                self._api_config, run_id=run_id
            )
        return await experiments_svc_async.getRun(
            self._data_plane_api_config, project_id=project_id, run_id=run_id
        )

    def _compare_runs(
        self,
        new_run_id: str,
        old_run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """The request ``compare_runs()`` sends."""
        if project_id is None:
            result = experiments_svc.getExperimentComparisonCompareWithLegacy(
                self._api_config,
                new_run_id=new_run_id,
                old_run_id=old_run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        else:
            result = experiments_svc.getExperimentComparison(
                self._data_plane_api_config,
                project_id=project_id,
                new_run_id=new_run_id,
                old_run_id=old_run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        # GetExperimentRunCompareResponse is a pass-through dict model
        return result.model_dump() if hasattr(result, "model_dump") else dict(result)

    async def _compare_runs_async(
        self,
        new_run_id: str,
        old_run_id: str,
        aggregate_function: Optional[str] = None,
        filters: Optional[Any] = None,
        *,
        project_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """The request ``compare_runs_async()`` sends."""
        if project_id is None:
            result = (
                await experiments_svc_async.getExperimentComparisonCompareWithLegacy(
                    self._api_config,
                    new_run_id=new_run_id,
                    old_run_id=old_run_id,
                    aggregate_function=aggregate_function,
                    filters=filters,
                )
            )
        else:
            result = await experiments_svc_async.getExperimentComparison(
                self._data_plane_api_config,
                project_id=project_id,
                new_run_id=new_run_id,
                old_run_id=old_run_id,
                aggregate_function=aggregate_function,
                filters=filters,
            )
        return result.model_dump() if hasattr(result, "model_dump") else dict(result)

    def _create_run(
        self, request: PostExperimentRunRequest, *, project_id: Optional[str] = None
    ) -> PostExperimentRunResponse:
        """The request ``create_run()`` sends."""
        if project_id is None:
            return experiments_svc.createRunLegacy(self._api_config, data=request)
        return experiments_svc.createRun(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _create_run_async(
        self, request: PostExperimentRunRequest, *, project_id: Optional[str] = None
    ) -> PostExperimentRunResponse:
        """The request ``create_run_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.createRunLegacy(
                self._api_config, data=request
            )
        return await experiments_svc_async.createRun(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _list_runs(
        self,
        dataset_id: Optional[str] = None,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        run_ids: Optional[List[str]] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
        dateRange: Optional[Any] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentRunsResponse:
        """The request ``list_runs()`` sends."""
        if project_id is None:
            api_config = self._api_config

            def send(**query: Any) -> GetExperimentRunsResponse:
                return experiments_svc.getRunsLegacy(api_config, **query)

        else:
            api_config = self._data_plane_api_config
            scoped_project_id = project_id

            def send(**query: Any) -> GetExperimentRunsResponse:
                return experiments_svc.getRuns(
                    api_config, project_id=scoped_project_id, **query
                )

        # Batch if the list is large enough to risk exceeding URL length limits.
        if run_ids and len(run_ids) > QUERY_BATCH_SIZE:
            return self._batched_list_runs(
                send,
                dataset_id=dataset_id,
                page=page,
                limit=limit,
                run_ids=run_ids,
                name=name,
                status=status,
                dateRange=dateRange,
                sort_by=sort_by,
                sort_order=sort_order,
            )
        return send(
            dataset_id=dataset_id,
            page=page,
            limit=limit,
            run_ids=run_ids,
            name=name,
            status=status,
            dateRange=dateRange,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    async def _list_runs_async(
        self,
        dataset_id: Optional[str] = None,
        page: Optional[int] = None,
        limit: Optional[int] = None,
        run_ids: Optional[List[str]] = None,
        name: Optional[str] = None,
        status: Optional[str] = None,
        dateRange: Optional[Any] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> GetExperimentRunsResponse:
        """The request ``list_runs_async()`` sends."""
        if project_id is None:
            api_config = self._api_config

            async def send(**query: Any) -> GetExperimentRunsResponse:
                return await experiments_svc_async.getRunsLegacy(api_config, **query)

        else:
            api_config = self._data_plane_api_config
            scoped_project_id = project_id

            async def send(**query: Any) -> GetExperimentRunsResponse:
                return await experiments_svc_async.getRuns(
                    api_config, project_id=scoped_project_id, **query
                )

        # Batch if the list is large enough to risk exceeding URL length limits.
        if run_ids and len(run_ids) > QUERY_BATCH_SIZE:
            return await self._batched_list_runs_async(
                send,
                dataset_id=dataset_id,
                page=page,
                limit=limit,
                run_ids=run_ids,
                name=name,
                status=status,
                dateRange=dateRange,
                sort_by=sort_by,
                sort_order=sort_order,
            )
        return await send(
            dataset_id=dataset_id,
            page=page,
            limit=limit,
            run_ids=run_ids,
            name=name,
            status=status,
            dateRange=dateRange,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def _update_run(
        self,
        run_id: str,
        request: PutExperimentRunRequest,
        *,
        project_id: Optional[str] = None,
    ) -> PutExperimentRunResponse:
        """The request ``update_run()`` sends."""
        if project_id is None:
            return experiments_svc.updateRunLegacy(
                self._api_config, run_id=run_id, data=request
            )
        return experiments_svc.updateRun(
            self._data_plane_api_config,
            project_id=project_id,
            run_id=run_id,
            data=request,
        )

    async def _update_run_async(
        self,
        run_id: str,
        request: PutExperimentRunRequest,
        *,
        project_id: Optional[str] = None,
    ) -> PutExperimentRunResponse:
        """The request ``update_run_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.updateRunLegacy(
                self._api_config, run_id=run_id, data=request
            )
        return await experiments_svc_async.updateRun(
            self._data_plane_api_config,
            project_id=project_id,
            run_id=run_id,
            data=request,
        )

    def _delete_run(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> DeleteExperimentRunResponse:
        """The request ``delete_run()`` sends."""
        if project_id is None:
            return experiments_svc.deleteRunLegacy(self._api_config, run_id=run_id)
        return experiments_svc.deleteRun(
            self._data_plane_api_config, project_id=project_id, run_id=run_id
        )

    async def _delete_run_async(
        self, run_id: str, *, project_id: Optional[str] = None
    ) -> DeleteExperimentRunResponse:
        """The request ``delete_run_async()`` sends."""
        if project_id is None:
            return await experiments_svc_async.deleteRunLegacy(
                self._api_config, run_id=run_id
            )
        return await experiments_svc_async.deleteRun(
            self._data_plane_api_config, project_id=project_id, run_id=run_id
        )


class MetricsAPI(BaseAPI):
    """Metrics API.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method, alias included, warns in its own name and then
    calls its private core, which sends the request and never warns. SDK code
    that reaches the operation calls the core, so the warning reaches only a
    caller who can pass ``project_id``.
    """

    # Sync methods
    def list(
        self,
        project: Optional[str] = None,
        name: Optional[str] = None,
        type: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> List[MetricItem]:
        """List metrics.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            project: Ignored. Deprecated, and will be removed in v2.0.
            name: Ignored. Deprecated, and will be removed in v2.0.
            type: Optional metric type to filter by.
            project_id: The project whose metrics are listed. Omitting it lists
                the classic API key's metrics, which is deprecated.
        """
        # Keep the legacy filters in the public signature for back-compat, but
        # warn because the dataplane metrics list endpoint no longer honors them.
        if project is not None or name is not None:
            _warn_ignored_metric_filters("list")
        if project_id is None:
            _warn_call_without_project_id("metrics", "list")
        return self._list(type=type, project_id=project_id)

    def create(
        self, request: CreateMetricRequest, *, project_id: Optional[str] = None
    ) -> CreateMetricResponse:
        """Create a metric.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            request: The metric to create.
            project_id: The project that owns the metric. Omitting it creates
                it in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "create")
        return self._create(request, project_id=project_id)

    def update(
        self, request: UpdateMetricRequest, *, project_id: Optional[str] = None
    ) -> UpdateMetricResponse:
        """Update a metric.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            request: The fields to update, with the metric's ``id``.
            project_id: The project that owns the metric. Omitting it updates
                it in the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "update")
        return self._update(request, project_id=project_id)

    def delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteMetricResponse:
        """Delete a metric.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            id: The metric to delete.
            project_id: The project that owns the metric. Omitting it deletes
                it from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "delete")
        return self._delete(id, project_id=project_id)

    # Async methods
    async def list_async(
        self,
        project: Optional[str] = None,
        name: Optional[str] = None,
        type: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> List[MetricItem]:
        """List metrics asynchronously. See ``list()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        # Keep the legacy filters in the public signature for back-compat, but
        # warn because the dataplane metrics list endpoint no longer honors them.
        if project is not None or name is not None:
            _warn_ignored_metric_filters("list_async")
        if project_id is None:
            _warn_call_without_project_id("metrics", "list_async")
        return await self._list_async(type=type, project_id=project_id)

    async def create_async(
        self, request: CreateMetricRequest, *, project_id: Optional[str] = None
    ) -> CreateMetricResponse:
        """Create a metric asynchronously. See ``create()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "create_async")
        return await self._create_async(request, project_id=project_id)

    async def update_async(
        self, request: UpdateMetricRequest, *, project_id: Optional[str] = None
    ) -> UpdateMetricResponse:
        """Update a metric asynchronously. See ``update()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "update_async")
        return await self._update_async(request, project_id=project_id)

    async def delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteMetricResponse:
        """Delete a metric asynchronously. See ``delete()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "delete_async")
        return await self._delete_async(id, project_id=project_id)

    # Backwards compatible aliases
    def get_metric(
        self, id: str, *, project_id: Optional[str] = None
    ) -> List[MetricItem]:
        """Get a metric (backwards compatible alias).

        Returns the metrics list filtered to ``id``, which is empty when the
        project holds no metric by that id.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            id: The metric to get.
            project_id: The project that owns the metric. Omitting it gets the
                metric from the classic API key's project, which is deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "get_metric")
        return self._list(id=id, project_id=project_id)

    def create_metric(
        self, request: CreateMetricRequest, *, project_id: Optional[str] = None
    ) -> CreateMetricResponse:
        """Create a metric (backwards compatible alias). See ``create()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "create_metric")
        return self._create(request, project_id=project_id)

    def update_metric(
        self, request: UpdateMetricRequest, *, project_id: Optional[str] = None
    ) -> UpdateMetricResponse:
        """Update a metric (backwards compatible alias). See ``update()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "update_metric")
        return self._update(request, project_id=project_id)

    def delete_metric(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteMetricResponse:
        """Delete a metric (backwards compatible alias). See ``delete()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        if project_id is None:
            _warn_call_without_project_id("metrics", "delete_metric")
        return self._delete(id, project_id=project_id)

    def list_metrics(
        self,
        project: Optional[str] = None,
        name: Optional[str] = None,
        type: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> List[MetricItem]:
        """List metrics (backwards compatible alias). See ``list()``.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)
        """
        # Keep the legacy filters in the public signature for back-compat, but
        # warn because the dataplane metrics list endpoint no longer honors them.
        if project is not None or name is not None:
            _warn_ignored_metric_filters("list_metrics")
        if project_id is None:
            _warn_call_without_project_id("metrics", "list_metrics")
        return self._list(type=type, project_id=project_id)

    # ---- Cores: send the request, never warn ----

    def _list(
        self,
        type: Optional[str] = None,
        id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> List[MetricItem]:
        if project_id is None:
            response = metrics_svc.getMetricsLegacy(self._api_config, type=type, id=id)
        else:
            response = metrics_svc.getMetrics(
                self._data_plane_api_config, project_id=project_id, type=type, id=id
            )
        # The public methods return the list the response wraps.
        return response.metrics

    async def _list_async(
        self,
        type: Optional[str] = None,
        id: Optional[str] = None,
        *,
        project_id: Optional[str] = None,
    ) -> List[MetricItem]:
        if project_id is None:
            response = await metrics_svc_async.getMetricsLegacy(
                self._api_config, type=type, id=id
            )
        else:
            response = await metrics_svc_async.getMetrics(
                self._data_plane_api_config, project_id=project_id, type=type, id=id
            )
        return response.metrics

    def _create(
        self, request: CreateMetricRequest, *, project_id: Optional[str] = None
    ) -> CreateMetricResponse:
        """The request ``create()`` sends."""
        if project_id is None:
            return metrics_svc.createMetricLegacy(self._api_config, data=request)
        return metrics_svc.createMetric(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    async def _create_async(
        self, request: CreateMetricRequest, *, project_id: Optional[str] = None
    ) -> CreateMetricResponse:
        """The request ``create_async()`` sends."""
        if project_id is None:
            return await metrics_svc_async.createMetricLegacy(
                self._api_config, data=request
            )
        return await metrics_svc_async.createMetric(
            self._data_plane_api_config, project_id=project_id, data=request
        )

    def _update(
        self, request: UpdateMetricRequest, *, project_id: Optional[str] = None
    ) -> UpdateMetricResponse:
        """The request ``update()`` sends."""
        metric_id, body = _split_metric_update(request)
        if project_id is None:
            return metrics_svc.updateMetricLegacy(
                self._api_config, metric_id=metric_id, data=body
            )
        return metrics_svc.updateMetric(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            data=body,
        )

    async def _update_async(
        self, request: UpdateMetricRequest, *, project_id: Optional[str] = None
    ) -> UpdateMetricResponse:
        """The request ``update_async()`` sends."""
        metric_id, body = _split_metric_update(request)
        if project_id is None:
            return await metrics_svc_async.updateMetricLegacy(
                self._api_config, metric_id=metric_id, data=body
            )
        return await metrics_svc_async.updateMetric(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            data=body,
        )

    def _delete(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteMetricResponse:
        """The request ``delete()`` sends."""
        if project_id is None:
            return metrics_svc.deleteMetricLegacy(self._api_config, metric_id=id)
        return metrics_svc.deleteMetric(
            self._data_plane_api_config, project_id=project_id, metric_id=id
        )

    async def _delete_async(
        self, id: str, *, project_id: Optional[str] = None
    ) -> DeleteMetricResponse:
        """The request ``delete_async()`` sends."""
        if project_id is None:
            return await metrics_svc_async.deleteMetricLegacy(
                self._api_config, metric_id=id
            )
        return await metrics_svc_async.deleteMetric(
            self._data_plane_api_config, project_id=project_id, metric_id=id
        )


class MetricVersionsAPI(BaseAPI):
    """Metric Versions API.

    Each metric has an immutable history of versions; one version at a time is
    marked as deployed (used by evaluations). Versions are nested under the
    parent metric, at ``/v1/projects/{project_id}/metrics/{metric_id}/versions``
    and at ``/v1/metrics/{metric_id}/versions``.

    A method that takes ``project_id`` sends the request with the data plane
    API key when given it, naming the project in the path. Without it, the
    request acts on the classic API key's project, is sent with that key, and
    issues a ``DeprecationWarning``.

    Each such public method warns in its own name and then calls its private
    core, which sends the request and never warns. SDK code that reaches the
    operation calls the core, so the warning reaches only a caller who can pass
    ``project_id``.
    """

    # Sync methods
    def list(
        self, metric_id: str, *, project_id: Optional[str] = None
    ) -> GetMetricVersionsResponse:
        """List all versions for a metric, oldest-first.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric whose versions are listed.
            project_id: The project that owns the metric. Omitting it lists the
                versions of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "list")
        return self._list(metric_id, project_id=project_id)

    def create(
        self,
        metric_id: str,
        request: CreateMetricVersionRequest,
        *,
        project_id: Optional[str] = None,
    ) -> CreateMetricVersionResponse:
        """Create a new version of a metric.

        Set ``request.deploy_immediately = True`` to atomically mark the new
        version as deployed in the same transaction.

        A data plane API key needs ``project.metric.post`` for the project, and
        also ``project.metric.put`` when ``request.deploy_immediately`` is true.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric the version belongs to.
            request: The version to create.
            project_id: The project that owns the metric. Omitting it creates a
                version of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "create")
        return self._create(metric_id, request, project_id=project_id)

    def deploy(
        self, metric_id: str, version_name: str, *, project_id: Optional[str] = None
    ) -> DeployMetricVersionResponse:
        """Deploy an existing version of a metric, replacing the live version.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric the version belongs to.
            version_name: The version to deploy.
            project_id: The project that owns the metric. Omitting it deploys a
                version of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "deploy")
        return self._deploy(metric_id, version_name, project_id=project_id)

    # Async methods
    async def list_async(
        self, metric_id: str, *, project_id: Optional[str] = None
    ) -> GetMetricVersionsResponse:
        """List all versions for a metric asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric whose versions are listed.
            project_id: The project that owns the metric. Omitting it lists the
                versions of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "list_async")
        return await self._list_async(metric_id, project_id=project_id)

    async def create_async(
        self,
        metric_id: str,
        request: CreateMetricVersionRequest,
        *,
        project_id: Optional[str] = None,
    ) -> CreateMetricVersionResponse:
        """Create a new version of a metric asynchronously.

        Set ``request.deploy_immediately = True`` to atomically mark the new
        version as deployed in the same transaction.

        A data plane API key needs ``project.metric.post`` for the project, and
        also ``project.metric.put`` when ``request.deploy_immediately`` is true.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric the version belongs to.
            request: The version to create.
            project_id: The project that owns the metric. Omitting it creates a
                version of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "create_async")
        return await self._create_async(metric_id, request, project_id=project_id)

    async def deploy_async(
        self, metric_id: str, version_name: str, *, project_id: Optional[str] = None
    ) -> DeployMetricVersionResponse:
        """Deploy an existing version of a metric asynchronously.

        Accepted keys:
            Data plane fine-grained API key with ``project_id``; Classic API key
            without ``project_id`` (deprecated)

        Args:
            metric_id: The metric the version belongs to.
            version_name: The version to deploy.
            project_id: The project that owns the metric. Omitting it deploys a
                version of a metric in the classic API key's project, which is
                deprecated.
        """
        if project_id is None:
            _warn_call_without_project_id("metric_versions", "deploy_async")
        return await self._deploy_async(metric_id, version_name, project_id=project_id)

    # ---- Cores: send the request, never warn ----

    def _list(
        self, metric_id: str, *, project_id: Optional[str] = None
    ) -> GetMetricVersionsResponse:
        """The request ``list()`` sends."""
        if project_id is None:
            return metric_versions_svc.getMetricVersionsLegacy(
                self._api_config, metric_id=metric_id
            )
        return metric_versions_svc.getMetricVersions(
            self._data_plane_api_config, project_id=project_id, metric_id=metric_id
        )

    async def _list_async(
        self, metric_id: str, *, project_id: Optional[str] = None
    ) -> GetMetricVersionsResponse:
        """The request ``list_async()`` sends."""
        if project_id is None:
            return await metric_versions_svc_async.getMetricVersionsLegacy(
                self._api_config, metric_id=metric_id
            )
        return await metric_versions_svc_async.getMetricVersions(
            self._data_plane_api_config, project_id=project_id, metric_id=metric_id
        )

    def _create(
        self,
        metric_id: str,
        request: CreateMetricVersionRequest,
        *,
        project_id: Optional[str] = None,
    ) -> CreateMetricVersionResponse:
        """The request ``create()`` sends."""
        if project_id is None:
            return metric_versions_svc.createMetricVersionLegacy(
                self._api_config, metric_id=metric_id, data=request
            )
        return metric_versions_svc.createMetricVersion(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            data=request,
        )

    async def _create_async(
        self,
        metric_id: str,
        request: CreateMetricVersionRequest,
        *,
        project_id: Optional[str] = None,
    ) -> CreateMetricVersionResponse:
        """The request ``create_async()`` sends."""
        if project_id is None:
            return await metric_versions_svc_async.createMetricVersionLegacy(
                self._api_config, metric_id=metric_id, data=request
            )
        return await metric_versions_svc_async.createMetricVersion(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            data=request,
        )

    def _deploy(
        self, metric_id: str, version_name: str, *, project_id: Optional[str] = None
    ) -> DeployMetricVersionResponse:
        """The request ``deploy()`` sends."""
        if project_id is None:
            return metric_versions_svc.deployMetricVersionLegacy(
                self._api_config, metric_id=metric_id, version_name=version_name
            )
        return metric_versions_svc.deployMetricVersion(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            version_name=version_name,
        )

    async def _deploy_async(
        self, metric_id: str, version_name: str, *, project_id: Optional[str] = None
    ) -> DeployMetricVersionResponse:
        """The request ``deploy_async()`` sends."""
        if project_id is None:
            return await metric_versions_svc_async.deployMetricVersionLegacy(
                self._api_config, metric_id=metric_id, version_name=version_name
            )
        return await metric_versions_svc_async.deployMetricVersion(
            self._data_plane_api_config,
            project_id=project_id,
            metric_id=metric_id,
            version_name=version_name,
        )


class SessionsAPI(BaseAPI):
    """Sessions API."""

    # The canonical spec only exposes session creation here. Session reads should
    # go through the event query/export helpers, keyed by session_id.

    @staticmethod
    def _coerce_start_session_request(
        data: Union[StartSessionRequest, Dict[str, Any]],
    ) -> StartSessionRequest:
        """Normalize session start inputs to the generated request model."""
        if isinstance(data, StartSessionRequest):
            return data

        if "session" in data:
            return StartSessionRequest(**data)

        # Older SDK callers pass the raw session payload directly. Keep accepting
        # that flat shape and wrap it into the nested request model for back-compat.
        warnings.warn(
            "Passing a flat session payload to sessions.start() is deprecated and "
            "will be removed in v2.0. Pass StartSessionRequest(session=...) or "
            "{'session': {...}} instead.",
            DeprecationWarning,
            stacklevel=3,
        )
        return StartSessionRequest.model_validate({"session": data})

    def start(
        self, data: Union[StartSessionRequest, Dict[str, Any]]
    ) -> PostSessionStartResponse:
        """Start a new session.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        request = self._coerce_start_session_request(data)
        return sessions_svc.startSessionLegacy(self._ingestion_api_config, data=request)

    # Async methods
    async def start_async(
        self, data: Union[StartSessionRequest, Dict[str, Any]]
    ) -> PostSessionStartResponse:
        """Start a new session asynchronously.

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        request = self._coerce_start_session_request(data)
        return await sessions_svc_async.startSessionLegacy(
            self._ingestion_api_config, data=request
        )

    # Backwards compatible aliases
    def create_session(
        self, request: Union[StartSessionRequest, Dict[str, Any]]
    ) -> PostSessionStartResponse:
        """Create/start a session (backwards compatible alias for start()).

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return self.start(request)

    def start_session(
        self, request: Union[StartSessionRequest, Dict[str, Any]]
    ) -> PostSessionStartResponse:
        """Start a session (backwards compatible alias for start()).

        Accepted keys:
            Ingestion API key; Classic API key (deprecated)
        """
        return self.start(request)


class HoneyHive:
    """Main HoneyHive API client.

    Provides an ergonomic interface to the HoneyHive API with both
    sync and async methods.

    Each method's "Accepted keys" section names the API keys it can send. An
    ingestion API key is passed as ``ingestion_api_key`` and a data plane
    fine-grained API key as ``data_plane_api_key``. Where a method names a
    typed key beside a classic API key, the classic API key is deprecated.
    Each key type, and where to create one, is described at
    <https://docs.honeyhive.ai/v2/workspace/api-keys#key-types>.

    Example::

        client = HoneyHive(data_plane_api_key="your-data-plane-api-key")

        # Sync
        configs = client.configurations.list(project_id="your-project-id")

        # Async
        configs = await client.configurations.list_async(project_id="your-project-id")

    Attributes:
        configurations: API for managing configurations.
        datapoints: API for managing datapoints.
        datasets: API for managing datasets.
        evaluators: Manage evaluator definitions and versions with a data plane key.
        evaluations: Backwards-compatible alias of experiments.
        events: API for managing events.
        experiments: API for managing experiment runs.
        metrics: API for managing metrics.
        sessions: API for managing sessions.
    """

    # The published constructor keeps every parameter it has ever accepted until
    # v2.0, so its argument count is fixed by compatibility and the suppression
    # below stays until then. This method therefore holds only the frozen
    # signature and the deprecation warnings; the construction logic lives in
    # _initialize, where the argument limit and every other lint still apply.
    # pylint: disable-next=too-many-arguments
    def __init__(
        self,
        api_key: Optional[str] = None,
        # `project` sits at positional slot #2 to mirror the legacy SDK shape
        # — pre-1.0 callers wrote `HoneyHive("key", "project-name")` positionally.
        # Keeping the slot reserved means those calls still execute (with a
        # DeprecationWarning) instead of binding the value to `base_url` or
        # raising TypeError. The argument is otherwise ignored.
        project: Optional[str] = None,
        *,
        ingestion_api_key: Optional[str] = None,
        data_plane_api_key: Optional[str] = None,
        # Primary URL parameter
        base_url: Optional[str] = None,
        # Backwards compatible alias for base_url
        server_url: Optional[str] = None,
        cp_base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        retry_config: Optional[Any] = None,
        rate_limit_calls: Optional[int] = None,
        rate_limit_window: Optional[float] = None,
        max_connections: Optional[int] = None,
        max_keepalive: Optional[int] = None,
        test_mode: Optional[bool] = None,
        verbose: Optional[bool] = None,
        tracer_instance: Optional[Any] = None,
    ) -> None:
        """Initialize the HoneyHive client.

        Deprecated parameters are accepted so existing calls keep working; each
        one passed emits a ``DeprecationWarning`` and is otherwise ignored. The
        client is built by ``_initialize`` from the parameters still in use.

        Args:
            api_key: Deprecated classic API key. Also read from HH_API_KEY.
                     Use data_plane_api_key and ingestion_api_key instead.
            ingestion_api_key: Ingestion API key (starts with ``hh_ingst_``) sent
                     with requests that create sessions or write events. Falls
                     back to the HH_INGESTION_API_KEY environment variable, then
                     to api_key. A value that is set but is not an ingestion key
                     raises ValueError here, at construction.
            data_plane_api_key: Fine-grained data plane API key (starts with
                     ``hh_fgdp_``), the credential for the operations that name
                     a project in their path. Falls back to the
                     HH_DATA_PLANE_API_KEY environment variable. Without either,
                     those operations raise MissingApiKeyError before sending,
                     because they refuse api_key. A value that is set but is not
                     a fine-grained data plane key raises ValueError here, at
                     construction.
            project: Deprecated and ignored; will be removed in v2.0. The
                backend infers project context from the API key and session.
            base_url: API base URL for HoneyHive.
                      Falls back to HH_API_URL env var, then https://api.dp1.us.honeyhive.ai.
            server_url: Alias for base_url, kept for callers written against the
                older name; base_url wins when both are given.
            cp_base_url: Deprecated and ignored; will be removed in v2.0. The
                SDK uses a single base_url for all operations.
            timeout: Request timeout in seconds. Falls back to the HH_API_TIMEOUT
                env var, then to the SDK default of 5s. Pass a larger value when
                fetching large payloads (e.g. datasets.list for many datasets).
            retry_config: Retry configuration for ``events.export()`` /
                ``events.export_async()``, the only methods that retry. A
                ``RetryConfig`` is used as-is. When omitted, ``HH_MAX_RETRIES``
                sets the retry budget (default 3).
            rate_limit_calls: Deprecated and ignored; will be removed in v2.0.
            rate_limit_window: Deprecated and ignored; will be removed in v2.0.
            max_connections: Deprecated and ignored; will be removed in v2.0.
            max_keepalive: Deprecated and ignored; will be removed in v2.0.
            test_mode: Recorded and exposed as ``HoneyHive.test_mode``.
            verbose: Recorded and exposed as ``HoneyHive.verbose``.
            tracer_instance: Deprecated and ignored; will be removed in v2.0.
        """
        deprecated_parameters = (
            ("project", project),
            ("cp_base_url", cp_base_url),
            ("rate_limit_calls", rate_limit_calls),
            ("rate_limit_window", rate_limit_window),
            ("max_connections", max_connections),
            ("max_keepalive", max_keepalive),
            ("tracer_instance", tracer_instance),
        )
        for name, value in deprecated_parameters:
            if value is not None:
                message = (
                    f"The {name!r} parameter to HoneyHive() is deprecated and "
                    "ignored; it will be removed in v2.0. Remove it from "
                    "HoneyHive() calls."
                )
                warnings.warn(message, DeprecationWarning, stacklevel=2)
                logger.warning(message)

        self._initialize(
            api_key=api_key,
            ingestion_api_key=ingestion_api_key,
            data_plane_api_key=data_plane_api_key,
            base_url=base_url,
            server_url=server_url,
            timeout=timeout,
            retry_config=retry_config,
            test_mode=test_mode,
            verbose=verbose,
        )

    def _initialize(
        self,
        *,
        api_key: Optional[str],
        ingestion_api_key: Optional[str],
        data_plane_api_key: Optional[str],
        base_url: Optional[str],
        server_url: Optional[str],
        timeout: Optional[float],
        retry_config: Optional[Any],
        test_mode: Optional[bool],
        verbose: Optional[bool],
    ) -> None:
        """Build the client from the parameters still in use.

        ``__init__`` holds the published signature and drops the deprecated
        parameters before calling here.
        """
        connection = ResolvedConfig.resolve(
            api_key=api_key,
            ingestion_api_key=ingestion_api_key,
            data_plane_api_key=data_plane_api_key,
            api_url=base_url or server_url,
        )
        self._api_key = connection.api_key or ""
        self._ingestion_api_key = connection.ingestion_api_key or ""
        self._data_plane_api_key = connection.data_plane_api_key or ""
        resolved_base_url = connection.api_url

        # Exposed through the timeout, test_mode, verbose and retry_config properties.
        self._timeout = timeout
        self._test_mode = test_mode if test_mode is not None else False
        self._verbose = verbose if verbose is not None else False
        self._retry_config = RetryConfig.from_optional(retry_config)

        # Create API config. The request timeout is resolved from the explicit
        # arg > HH_API_TIMEOUT env var; when neither is set we omit the key so
        # the APIConfig default (5.0s) is preserved. Note: passing timeout=None
        # to HoneyHive() keeps the default (None means "unset" here), whereas
        # APIConfig(timeout=None) disables timeouts at the low level.
        api_config_kwargs: Dict[str, Any] = {
            "base_path": resolved_base_url,
            "access_token": self._api_key,
        }
        resolved_timeout = _resolve_api_timeout(timeout)
        if resolved_timeout is not None:
            api_config_kwargs["timeout"] = resolved_timeout
        self._api_config = APIConfig(**api_config_kwargs)

        # Only the namespaces with wrappers for a typed key's operations take
        # that key; they derive the configuration for those requests from
        # `_api_config` and the key at call time (see
        # BaseAPI._typed_api_config), so there is one configuration object for
        # a caller to mutate. Every other namespace sends `_api_config` as it
        # always has.
        self.charts = ChartsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.evaluators = EvaluatorsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.configurations = ConfigurationsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.datapoints = DatapointsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.datasets = DatasetsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.events = EventsAPI(
            self._api_config,
            self._ingestion_api_key,
            data_plane_api_key=self._data_plane_api_key,
            retry_config=self._retry_config,
        )
        self.experiments = ExperimentsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.metrics = MetricsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.metric_versions = MetricVersionsAPI(
            self._api_config, data_plane_api_key=self._data_plane_api_key
        )
        self.sessions = SessionsAPI(self._api_config, self._ingestion_api_key)

        # Alias for backwards compatibility
        self.evaluations = self.experiments

    @property
    def test_mode(self) -> bool:
        """Return whether client is in test mode."""
        return self._test_mode

    @property
    def verbose(self) -> bool:
        """Return whether verbose mode is enabled."""
        return self._verbose

    @property
    def timeout(self) -> Optional[float]:
        """Return the configured timeout."""
        return self._timeout

    @property
    def retry_config(self) -> RetryConfig:
        """Retry configuration used by ``events.export()`` / ``export_async()``."""
        return self._retry_config

    @property
    def api_config(self) -> APIConfig:
        """Access the underlying API configuration."""
        return self._api_config

    @property
    def api_key(self) -> str:
        """The deprecated classic API key, or an empty string when none is set."""
        return self._api_key

    @property
    def ingestion_api_key(self) -> str:
        """The ingestion API key, or ``""`` when api_key is used for ingestion too."""
        return self._ingestion_api_key

    @property
    def data_plane_api_key(self) -> str:
        """The fine-grained data plane API key, or ``""`` when none is configured."""
        return self._data_plane_api_key

    @property
    def server_url(self) -> str:
        """Get the HoneyHive API server URL."""
        return self._api_config.base_path

    @server_url.setter
    def server_url(self, value: str) -> None:
        """Set the HoneyHive API server URL."""
        self._api_config.base_path = value
