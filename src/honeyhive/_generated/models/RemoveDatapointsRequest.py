from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["RemoveDatapointsRequest"]


class RemoveDatapointsRequest(BaseModel):
    """
    RemoveDatapointsRequest model
        Request body for POST /v1/projects/{project_id}/datasets/{dataset_id}/datapoints/remove
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    datapoint_ids: List[str] = Field(validation_alias="datapoint_ids")
