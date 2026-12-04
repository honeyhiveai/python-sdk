from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from .DatasetVersion import DatasetVersion

__all__ = ["PatchDatasetVersionResponse"]


class PatchDatasetVersionResponse(BaseModel):
    """
    PatchDatasetVersionResponse model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    success: Literal[True] = Field(validation_alias="success")

    data: DatasetVersion = Field(validation_alias="data")
