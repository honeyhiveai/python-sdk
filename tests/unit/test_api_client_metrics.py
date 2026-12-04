"""Unit tests for the requests ``MetricsAPI`` sends to update and delete a metric.

With ``project_id``, each method sends the project-scoped operation on the data
plane key and raises no warning. Without it, each sends the flat path-id
operation on the classic API key and raises exactly one ``DeprecationWarning``.

``update`` takes a request with the metric's ``id`` inside it and sends that
id in the path, with the rest of the request as the body. On both arms, the
body must be the JSON the body-id operation receives for the same request,
minus ``id``, including nulls nested in ``threshold`` and in a ``categories``
item, and any key the model does not declare.

``delete`` sends its argument in the path and nothing in the query, so the
flat arm cannot reach the query-id operation, whose generated signature is the
same as the path-id one's.

The httpx client inside the generated services is stubbed, so the real
generated functions build each request and these tests read what they would
send.
"""

import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Dict, Iterator, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from honeyhive._generated.api_config import APIConfig
from honeyhive._generated.services import Metrics_service as metrics_svc
from honeyhive.api.client import HoneyHive
from honeyhive.models import UpdateMetricRequest

pytestmark = pytest.mark.filterwarnings("error")

PROJECT_KEY = "hh_" + "x" * 32
DATA_PLANE_KEY = "hh_fgdp_" + "A" * 24 + "_" + "b" * 64
PROJECT_ID = "p1"
METRIC_ID = "01JD6Z1Q8M5V3T0K9R2W4X7Y6B"
METRIC_PATH = f"/v1/metrics/{METRIC_ID}"
SCOPED_METRIC_PATH = f"/v1/projects/{PROJECT_ID}/metrics/{METRIC_ID}"
UPDATED: Dict[str, Any] = {"updated": True}
DELETED: Dict[str, Any] = {"deleted": True}

RENAME = UpdateMetricRequest(id=METRIC_ID, name="n")
NESTED_NULLS = UpdateMetricRequest(
    id=METRIC_ID,
    name="n",
    threshold={"min": 0, "max": None},
    categories=[{"category": "good", "score": None}],
)
NON_OBJECT_CATEGORY = UpdateMetricRequest(id=METRIC_ID, categories=["good"])
# The body-id and path-id generated models type ``filters`` as different
# classes, so the body has to carry the request's own.
WITH_FILTERS = UpdateMetricRequest.model_validate(
    {
        "id": METRIC_ID,
        "filters": {
            "filterArray": [
                {
                    "field": "event_type",
                    "operator": "is",
                    "value": "model",
                    "type": "string",
                }
            ]
        },
    }
)
# The public model accepts keys it does not declare, so they reach the body.
UNDECLARED_KEY = UpdateMetricRequest.model_validate(
    {"id": METRIC_ID, "name": "n", "undeclared": "kept"}
)

REQUESTS = [
    pytest.param(RENAME, id="rename"),
    pytest.param(NESTED_NULLS, id="nested-nulls"),
    pytest.param(NON_OBJECT_CATEGORY, id="non-object-category"),
    pytest.param(WITH_FILTERS, id="filters"),
    pytest.param(UNDECLARED_KEY, id="undeclared-key"),
]


@dataclass(frozen=True)
class Arm:
    """One arm of a twin: what a call sends with or without ``project_id``."""

    project_id: Optional[str]
    method: str
    path: str
    key: str


FLAT = Arm(None, "put", METRIC_PATH, PROJECT_KEY)
SCOPED = Arm(PROJECT_ID, "patch", SCOPED_METRIC_PATH, DATA_PLANE_KEY)
ARMS = [pytest.param(FLAT, id="flat"), pytest.param(SCOPED, id="scoped")]

DELETE_ARMS = [
    pytest.param(Arm(None, "delete", METRIC_PATH, PROJECT_KEY), id="flat"),
    pytest.param(
        Arm(PROJECT_ID, "delete", SCOPED_METRIC_PATH, DATA_PLANE_KEY), id="scoped"
    ),
]


def _response(body: Dict[str, Any]) -> Mock:
    response = Mock()
    response.status_code = 200
    response.json.return_value = body
    return response


@contextmanager
def _sync_transport(body: Dict[str, Any]) -> Iterator[MagicMock]:
    """Stub the sync services' httpx client, yielding its ``request``."""
    with patch(
        "honeyhive._generated.services.Metrics_service.httpx.Client"
    ) as client_cls:
        client = MagicMock()
        client.request.return_value = _response(body)
        client_cls.return_value.__enter__.return_value = client
        yield client.request


@contextmanager
def _async_transport(body: Dict[str, Any]) -> Iterator[MagicMock]:
    """Stub the async services' httpx client, yielding its ``request``."""
    with patch(
        "honeyhive._generated.services.async_Metrics_service.httpx.AsyncClient"
    ) as client_cls:
        client = MagicMock()
        client.request = AsyncMock(return_value=_response(body))
        client_cls.return_value.__aenter__.return_value = client
        yield client.request


@contextmanager
def _warns_as(arm: Arm) -> Iterator[None]:
    """Expect exactly the warnings a call on ``arm`` raises.

    A call without ``project_id`` raises one ``DeprecationWarning``. A call
    with it raises none, which the module's mark enforces. Any other warning
    escapes ``pytest.warns`` and fails the test under that mark too.
    """
    if arm.project_id is not None:
        yield
        return
    with pytest.warns(DeprecationWarning) as caught:
        yield
    assert len(caught) == 1


def _client() -> HoneyHive:
    with patch.dict(os.environ, {}, clear=True):
        return HoneyHive(api_key=PROJECT_KEY, data_plane_api_key=DATA_PLANE_KEY)


def _sent(request: MagicMock) -> Tuple[str, str, Dict[str, Any]]:
    """The method, path, and keyword arguments of the one request sent."""
    request.assert_called_once()
    method, url = request.call_args.args[:2]
    return method, str(url), request.call_args.kwargs


def _body_id_body(request: UpdateMetricRequest) -> Dict[str, Any]:
    """What the body-id operation sends for ``request``, without ``id``."""
    with _sync_transport(UPDATED) as sent:
        metrics_svc.updateMetricBodyIdLegacy(APIConfig(), data=request)
    body: Dict[str, Any] = _sent(sent)[2]["json"]
    assert body.pop("id") == METRIC_ID
    return body


def _assert_key(kwargs: Dict[str, Any], key: str) -> None:
    assert kwargs["headers"]["Authorization"] == f"Bearer {key}"


@pytest.mark.parametrize("arm", ARMS)
class TestUpdate:
    """``update`` sends the request's id in the path and the rest as the body."""

    def test_update_sends_the_id_in_the_path(self, arm: Arm) -> None:
        with _sync_transport(UPDATED) as sent, _warns_as(arm):
            result = _client().metrics.update(RENAME, project_id=arm.project_id)

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["json"] == {"name": "n"}
        _assert_key(kwargs, arm.key)
        assert result.updated is True

    @pytest.mark.asyncio
    async def test_update_async_sends_the_id_in_the_path(self, arm: Arm) -> None:
        with _async_transport(UPDATED) as sent, _warns_as(arm):
            result = await _client().metrics.update_async(
                RENAME, project_id=arm.project_id
            )

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["json"] == {"name": "n"}
        _assert_key(kwargs, arm.key)
        assert result.updated is True

    def test_update_metric_alias_sends_the_same_request(self, arm: Arm) -> None:
        with _sync_transport(UPDATED) as sent, _warns_as(arm):
            _client().metrics.update_metric(RENAME, project_id=arm.project_id)

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["json"] == {"name": "n"}
        _assert_key(kwargs, arm.key)

    def test_update_keeps_nulls_nested_in_threshold_and_categories(
        self, arm: Arm
    ) -> None:
        with _sync_transport(UPDATED) as sent, _warns_as(arm):
            _client().metrics.update(NESTED_NULLS, project_id=arm.project_id)

        assert _sent(sent)[2]["json"] == {
            "name": "n",
            "threshold": {"min": 0, "max": None},
            "categories": [{"category": "good", "score": None}],
        }

    @pytest.mark.parametrize("request_", REQUESTS)
    def test_update_body_is_the_body_id_body_without_id(
        self, arm: Arm, request_: UpdateMetricRequest
    ) -> None:
        expected = _body_id_body(request_)

        with _sync_transport(UPDATED) as sent, _warns_as(arm):
            _client().metrics.update(request_, project_id=arm.project_id)

        assert _sent(sent)[2]["json"] == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize("request_", REQUESTS)
    async def test_update_async_body_is_the_body_id_body_without_id(
        self, arm: Arm, request_: UpdateMetricRequest
    ) -> None:
        expected = _body_id_body(request_)

        with _async_transport(UPDATED) as sent, _warns_as(arm):
            await _client().metrics.update_async(request_, project_id=arm.project_id)

        assert _sent(sent)[2]["json"] == expected


@pytest.mark.parametrize("arm", DELETE_ARMS)
class TestDelete:
    """``delete`` sends its argument in the path and nothing in the query."""

    def test_delete_sends_the_id_in_the_path(self, arm: Arm) -> None:
        with _sync_transport(DELETED) as sent, _warns_as(arm):
            result = _client().metrics.delete(METRIC_ID, project_id=arm.project_id)

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["params"] == []
        _assert_key(kwargs, arm.key)
        assert result.deleted is True

    @pytest.mark.asyncio
    async def test_delete_async_sends_the_id_in_the_path(self, arm: Arm) -> None:
        with _async_transport(DELETED) as sent, _warns_as(arm):
            result = await _client().metrics.delete_async(
                METRIC_ID, project_id=arm.project_id
            )

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["params"] == []
        _assert_key(kwargs, arm.key)
        assert result.deleted is True

    def test_delete_metric_alias_sends_the_same_request(self, arm: Arm) -> None:
        with _sync_transport(DELETED) as sent, _warns_as(arm):
            _client().metrics.delete_metric(METRIC_ID, project_id=arm.project_id)

        method, path, kwargs = _sent(sent)
        assert (method, path) == (arm.method, arm.path)
        assert kwargs["params"] == []
        _assert_key(kwargs, arm.key)
