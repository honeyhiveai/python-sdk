from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormStringInput"]


class HumanScoreFormStringInput(BaseModel):
    """
    HumanScoreFormStringInput model
        Single-line or multiline text input for a string score.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["string"] = Field(validation_alias="type")

    control: str = Field(validation_alias="control")
