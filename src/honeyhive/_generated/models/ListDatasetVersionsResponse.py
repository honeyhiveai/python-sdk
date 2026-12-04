from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from .DatasetVersion import DatasetVersion
from .Pagination import Pagination

__all__ = ["ListDatasetVersionsResponse"]


class ListDatasetVersionsResponse(BaseModel):
    """
    ListDatasetVersionsResponse model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    success: Literal[True] = Field(validation_alias="success")

    data: List[DatasetVersion] = Field(validation_alias="data")

    pagination: Pagination = Field(validation_alias="pagination")
