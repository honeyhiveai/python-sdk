from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["ExperimentDatapointScore"]


class ExperimentDatapointScore(BaseModel):
    """
    ExperimentDatapointScore model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    field: str = Field(validation_alias="field")

    event_name: str = Field(validation_alias="event_name")

    event_type: str = Field(validation_alias="event_type")

    value: float = Field(validation_alias="value")
