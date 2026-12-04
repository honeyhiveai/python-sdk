from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormNumberInput"]


class HumanScoreFormNumberInput(BaseModel):
    """
    HumanScoreFormNumberInput model
        Number input for a numeric score.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["numeric"] = Field(validation_alias="type")

    control: Literal["number"] = Field(validation_alias="control")
