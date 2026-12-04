from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["HumanScoreFormCategoricalInput"]


class HumanScoreFormCategoricalInput(BaseModel):
    """
    HumanScoreFormCategoricalInput model
        Dropdown or radio buttons for choosing a category from the score schema.
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    type: Literal["categorical"] = Field(validation_alias="type")

    control: str = Field(validation_alias="control")
