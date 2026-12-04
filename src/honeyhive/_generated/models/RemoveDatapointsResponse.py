from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from .RemoveDatapointsResponseData import RemoveDatapointsResponseData

__all__ = ["RemoveDatapointsResponse"]


class RemoveDatapointsResponse(BaseModel):
    """
    RemoveDatapointsResponse model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    success: Literal[True] = Field(validation_alias="success")

    data: RemoveDatapointsResponseData = Field(validation_alias="data")
