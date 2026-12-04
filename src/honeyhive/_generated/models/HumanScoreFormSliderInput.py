from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormSliderInput"]


class HumanScoreFormSliderInput(BaseModel):
    """
    HumanScoreFormSliderInput model
        Slider for a numeric score. Integer scores require whole-number bounds and step.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["numeric"] = Field(validation_alias="type")

    control: Literal["slider"] = Field(validation_alias="control")

    min: float = Field(validation_alias="min")

    max: float = Field(validation_alias="max")

    step: float = Field(validation_alias="step")
