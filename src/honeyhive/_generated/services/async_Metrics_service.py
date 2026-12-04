from typing import *

import httpx

from ..api_config import (
    APIConfig,
    HTTPException,
    _raise_http_exception,
    _serialize_query_params,
)
from ..models import *


async def getMetricsLegacy(
    api_config_override: Optional[APIConfig] = None,
    *,
    type: Optional[str] = None,
    id: Optional[str] = None,
) -> GetMetricsResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {"type": type, "id": id}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "get",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
        )

    if response.status_code != 200:
        _raise_http_exception("getMetricsLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return GetMetricsResponse(**body) if body is not None else GetMetricsResponse()


async def createMetricLegacy(
    api_config_override: Optional[APIConfig] = None, *, data: CreateMetricRequest
) -> CreateMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "post",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("createMetricLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return CreateMetricResponse(**body) if body is not None else CreateMetricResponse()


async def updateMetricBodyIdLegacy(
    api_config_override: Optional[APIConfig] = None, *, data: LegacyUpdateMetricRequest
) -> UpdateMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "put",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("updateMetricBodyIdLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return UpdateMetricResponse(**body) if body is not None else UpdateMetricResponse()


async def deleteMetricQueryIdLegacy(
    api_config_override: Optional[APIConfig] = None, *, metric_id: str
) -> DeleteMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {"metric_id": metric_id}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "delete",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
        )

    if response.status_code != 200:
        _raise_http_exception("deleteMetricQueryIdLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return DeleteMetricResponse(**body) if body is not None else DeleteMetricResponse()


async def getMetrics(
    api_config_override: Optional[APIConfig] = None,
    *,
    project_id: str,
    type: Optional[str] = None,
    id: Optional[str] = None,
) -> GetMetricsResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/projects/{project_id}/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {"type": type, "id": id}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "get",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
        )

    if response.status_code != 200:
        _raise_http_exception("getMetrics", response)
    else:
        body = None if 200 == 204 else response.json()

    return GetMetricsResponse(**body) if body is not None else GetMetricsResponse()


async def createMetric(
    api_config_override: Optional[APIConfig] = None,
    *,
    project_id: str,
    data: CreateMetricRequest,
) -> CreateMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/projects/{project_id}/metrics"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "post",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("createMetric", response)
    else:
        body = None if 200 == 204 else response.json()

    return CreateMetricResponse(**body) if body is not None else CreateMetricResponse()


async def updateMetricLegacy(
    api_config_override: Optional[APIConfig] = None,
    *,
    metric_id: str,
    data: UpdateMetricRequest,
) -> UpdateMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics/{metric_id}"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "put",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("updateMetricLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return UpdateMetricResponse(**body) if body is not None else UpdateMetricResponse()


async def deleteMetricLegacy(
    api_config_override: Optional[APIConfig] = None, *, metric_id: str
) -> DeleteMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics/{metric_id}"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "delete",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
        )

    if response.status_code != 200:
        _raise_http_exception("deleteMetricLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return DeleteMetricResponse(**body) if body is not None else DeleteMetricResponse()


async def deleteMetric(
    api_config_override: Optional[APIConfig] = None, *, project_id: str, metric_id: str
) -> DeleteMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/projects/{project_id}/metrics/{metric_id}"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "delete",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
        )

    if response.status_code != 200:
        _raise_http_exception("deleteMetric", response)
    else:
        body = None if 200 == 204 else response.json()

    return DeleteMetricResponse(**body) if body is not None else DeleteMetricResponse()


async def updateMetric(
    api_config_override: Optional[APIConfig] = None,
    *,
    project_id: str,
    metric_id: str,
    data: UpdateMetricRequest,
) -> UpdateMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/projects/{project_id}/metrics/{metric_id}"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "patch",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("updateMetric", response)
    else:
        body = None if 200 == 204 else response.json()

    return UpdateMetricResponse(**body) if body is not None else UpdateMetricResponse()


async def runMetricLegacy(
    api_config_override: Optional[APIConfig] = None, *, data: RunMetricRequest
) -> RunMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics/run"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "post",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("runMetricLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return RunMetricResponse(**body) if body is not None else RunMetricResponse()


async def runMetric(
    api_config_override: Optional[APIConfig] = None,
    *,
    project_id: str,
    data: RunMetricRequest,
) -> RunMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/projects/{project_id}/metrics/run"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "post",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("runMetric", response)
    else:
        body = None if 200 == 204 else response.json()

    return RunMetricResponse(**body) if body is not None else RunMetricResponse()


async def runMetricRunMetricPathLegacy(
    api_config_override: Optional[APIConfig] = None, *, data: LegacyRunMetricRequest
) -> RunMetricResponse:
    api_config = api_config_override if api_config_override else APIConfig()

    base_path = api_config.base_path
    path = f"/v1/metrics/run_metric"
    headers = api_config.get_default_headers()
    query_params: Dict[str, Any] = {}

    query_params = {
        key: value for (key, value) in query_params.items() if value is not None
    }

    async with httpx.AsyncClient(
        base_url=base_path, verify=api_config.verify, timeout=api_config.timeout
    ) as client:
        response = await client.request(
            "post",
            httpx.URL(path),
            headers=headers,
            params=_serialize_query_params(query_params),
            json=data.model_dump(exclude_none=True),
        )

    if response.status_code != 200:
        _raise_http_exception("runMetricRunMetricPathLegacy", response)
    else:
        body = None if 200 == 204 else response.json()

    return RunMetricResponse(**body) if body is not None else RunMetricResponse()
