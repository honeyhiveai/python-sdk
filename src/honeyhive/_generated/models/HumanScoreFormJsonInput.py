from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormJsonInput"]


class HumanScoreFormJsonInput(BaseModel):
    """
    HumanScoreFormJsonInput model
        JSON editor for entering a score that conforms to a custom score schema.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["generic"] = Field(validation_alias="type")

    control: Literal["json"] = Field(validation_alias="control")
