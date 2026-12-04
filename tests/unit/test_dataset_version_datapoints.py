"""Unit tests for reading every datapoint of one dataset version."""

import os
from typing import Any, List
from unittest.mock import patch

from honeyhive._generated.models import (
    DatasetVersionDatapoint,
    ListDatasetVersionDatapointsResponse,
    Pagination,
)
from honeyhive.api import client as client_module
from honeyhive.api.client import HoneyHive

DATA_PLANE_KEY = "hh_fgdp_" + "A" * 24 + "_" + "b" * 64
PROJECT_KEY = "hh_" + "x" * 32


def _page(
    ids: List[str], page: int, has_next: bool
) -> ListDatasetVersionDatapointsResponse:
    return ListDatasetVersionDatapointsResponse(
        success=True,
        data=[
            DatasetVersionDatapoint(
                id=datapoint_id,
                inputs={"q": datapoint_id},
                history=[],
                ground_truth=None,
                metadata=None,
                linked_event=None,
                created_at="2026-01-01T00:00:00.000Z",
                updated_at=None,
            )
            for datapoint_id in ids
        ],
        pagination=Pagination(
            page=page,
            limit=100,
            total=0,
            total_unfiltered=0,
            total_pages=0,
            has_next=has_next,
            has_prev=page > 1,
        ),
    )


def test_reads_pages_until_the_last_with_the_data_plane_key() -> None:
    with patch.dict(os.environ, {}, clear=True):
        client = HoneyHive(api_key=PROJECT_KEY, data_plane_api_key=DATA_PLANE_KEY)
    pages = [_page(["a", "b"], 1, True), _page(["c"], 2, False)]
    with patch.object(
        client_module.datasets_svc, "listDatasetVersionDatapoints", side_effect=pages
    ) as listed:
        datapoints = client.datasets._list_version_datapoints("p1", "ds1", 3)

    assert [datapoint.id for datapoint in datapoints] == ["a", "b", "c"]
    calls: List[Any] = listed.call_args_list
    assert [call.kwargs["page"] for call in calls] == [1, 2]
    for call in calls:
        assert call.kwargs["project_id"] == "p1"
        assert call.kwargs["dataset_id"] == "ds1"
        assert call.kwargs["dataset_version"] == 3
        assert call.kwargs["limit"] == 100
        (api_config,) = call.args
        assert api_config.access_token == DATA_PLANE_KEY
