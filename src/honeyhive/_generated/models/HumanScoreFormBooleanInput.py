from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormBooleanInput"]


class HumanScoreFormBooleanInput(BaseModel):
    """
    HumanScoreFormBooleanInput model
        Thumbs up or thumbs down input for a boolean score.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["boolean"] = Field(validation_alias="type")

    control: Literal["radio"] = Field(validation_alias="control")

    true_label: Optional[str] = Field(validation_alias="true_label", default=None)

    false_label: Optional[str] = Field(validation_alias="false_label", default=None)
