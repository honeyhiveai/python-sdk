from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from .DatasetVersionDatapoint import DatasetVersionDatapoint
from .Pagination import Pagination

__all__ = ["ListDatasetVersionDatapointsResponse"]


class ListDatasetVersionDatapointsResponse(BaseModel):
    """
    ListDatasetVersionDatapointsResponse model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    success: Literal[True] = Field(validation_alias="success")

    data: List[DatasetVersionDatapoint] = Field(validation_alias="data")

    pagination: Pagination = Field(validation_alias="pagination")
