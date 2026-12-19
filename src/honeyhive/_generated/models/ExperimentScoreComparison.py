from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["ExperimentScoreComparison"]


class ExperimentScoreComparison(BaseModel):
    """
    ExperimentScoreComparison model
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

    old_aggregate: float = Field(validation_alias="old_aggregate")

    new_aggregate: float = Field(validation_alias="new_aggregate")

    old_values: List[float] = Field(validation_alias="old_values")

    new_values: List[float] = Field(validation_alias="new_values")

    found_count: int = Field(validation_alias="found_count")

    improved_count: int = Field(validation_alias="improved_count")

    degraded_count: int = Field(validation_alias="degraded_count")

    same_count: int = Field(validation_alias="same_count")

    improved: List[str] = Field(validation_alias="improved")

    degraded: List[str] = Field(validation_alias="degraded")

    same: List[str] = Field(validation_alias="same")
