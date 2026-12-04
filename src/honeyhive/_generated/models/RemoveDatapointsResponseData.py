from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["RemoveDatapointsResponseData"]


class RemoveDatapointsResponseData(BaseModel):
    """
    RemoveDatapointsResponseData model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    removed: int = Field(validation_alias="removed")

    dataset_version: Optional[int] = Field(validation_alias="dataset_version")
