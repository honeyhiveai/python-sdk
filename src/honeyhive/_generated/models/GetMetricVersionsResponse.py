from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

from .MetricVersion import MetricVersion

__all__ = ["GetMetricVersionsResponse"]


class GetMetricVersionsResponse(BaseModel):
    """
    GetMetricVersionsResponse model
        The versions of a metric, oldest first.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    success: Literal[True] = Field(validation_alias="success")

    data: List[MetricVersion] = Field(validation_alias="data")
