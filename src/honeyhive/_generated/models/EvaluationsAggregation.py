from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

from .ExperimentScoreAggregate import ExperimentScoreAggregate

__all__ = ["EvaluationsAggregation"]


class EvaluationsAggregation(BaseModel):
    """
    EvaluationsAggregation model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    aggregation_function: str = Field(validation_alias="aggregation_function")

    details: List[ExperimentScoreAggregate] = Field(validation_alias="details")
