"""Unit tests for ``DatasetsAPI.set_version_label`` and its async twin.

The method sends its own request body so a ``None`` label reaches the API as
``null``, which clears the label.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import httpx
import pytest

from honeyhive import HoneyHive
from honeyhive._generated.api_config import HTTPException

DATA_PLANE_KEY = "hh_fgdp_" + "A" * 24 + "_" + "b" * 64
REAL_CLIENT = httpx.Client
REAL_ASYNC_CLIENT = httpx.AsyncClient


def _version(label: Optional[str]) -> Dict[str, Any]:
    return {
        "dataset_id": "dataset-1",
        "version": 2,
        "added": 1,
        "edited": 0,
        "removed": 0,
        "created_at": "2026-11-18T00:00:00.000Z",
        "created_by_actor_type": "USER",
        "created_by_actor_id": "user-1",
        "label": label,
    }


class _Recorder:
    """Answers every request with ``status`` and ``body`` and keeps the requests."""

    def __init__(self, status: int, body: Dict[str, Any]) -> None:
        self.status = status
        self.body = body
        self.requests: List[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)

    def client(self, **kwargs: Any) -> httpx.Client:
        return REAL_CLIENT(transport=httpx.MockTransport(self), **kwargs)

    def async_client(self, **kwargs: Any) -> httpx.AsyncClient:
        return REAL_ASYNC_CLIENT(transport=httpx.MockTransport(self), **kwargs)


@pytest.fixture(name="client")
def _client() -> HoneyHive:
    with patch.dict(os.environ, {}, clear=True):
        return HoneyHive(data_plane_api_key=DATA_PLANE_KEY)


class TestSetVersionLabel:
    """The request ``set_version_label`` sends and what it returns."""

    def test_sends_the_label_with_the_data_plane_key(self, client: HoneyHive) -> None:
        recorder = _Recorder(200, {"success": True, "data": _version("Golden set")})

        with patch("honeyhive.api.client.httpx.Client", recorder.client):
            result = client.datasets.set_version_label(
                "dataset-1", 2, "Golden set", project_id="project-1"
            )

        (request,) = recorder.requests
        assert request.method == "PATCH"
        assert (
            request.url.path == "/v1/projects/project-1/datasets/dataset-1/versions/2"
        )
        assert json.loads(request.content) == {"label": "Golden set"}
        assert request.headers["Authorization"] == f"Bearer {DATA_PLANE_KEY}"
        assert result.data.label == "Golden set"

    def test_sends_null_to_clear_the_label(self, client: HoneyHive) -> None:
        recorder = _Recorder(200, {"success": True, "data": _version(None)})

        with patch("honeyhive.api.client.httpx.Client", recorder.client):
            result = client.datasets.set_version_label(
                "dataset-1", 2, None, project_id="project-1"
            )

        assert json.loads(recorder.requests[0].content) == {"label": None}
        assert result.data.label is None

    def test_raises_the_api_error(self, client: HoneyHive) -> None:
        recorder = _Recorder(404, {"error": "Version 9 of dataset dataset-1 not found"})

        with patch("honeyhive.api.client.httpx.Client", recorder.client):
            with pytest.raises(HTTPException) as raised:
                client.datasets.set_version_label(
                    "dataset-1", 9, "Later", project_id="project-1"
                )

        assert raised.value.status_code == 404


class TestSetVersionLabelAsync:
    """``set_version_label_async`` sends the same request."""

    @pytest.mark.asyncio
    async def test_sends_null_to_clear_the_label(self, client: HoneyHive) -> None:
        recorder = _Recorder(200, {"success": True, "data": _version(None)})

        with patch("honeyhive.api.client.httpx.AsyncClient", recorder.async_client):
            result = await client.datasets.set_version_label_async(
                "dataset-1", 2, None, project_id="project-1"
            )

        (request,) = recorder.requests
        assert request.method == "PATCH"
        assert (
            request.url.path == "/v1/projects/project-1/datasets/dataset-1/versions/2"
        )
        assert json.loads(request.content) == {"label": None}
        assert result.data.label is None
