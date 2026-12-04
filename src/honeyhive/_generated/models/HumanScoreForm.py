from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

from .HumanScoreFormBooleanInput import HumanScoreFormBooleanInput
from .HumanScoreFormCategoricalInput import HumanScoreFormCategoricalInput
from .HumanScoreFormJsonInput import HumanScoreFormJsonInput
from .HumanScoreFormNumberInput import HumanScoreFormNumberInput
from .HumanScoreFormSliderInput import HumanScoreFormSliderInput
from .HumanScoreFormStarsInput import HumanScoreFormStarsInput
from .HumanScoreFormStringInput import HumanScoreFormStringInput

__all__ = ["HumanScoreForm"]


class HumanScoreForm(BaseModel):
    """
    HumanScoreForm model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    input: Union[
        HumanScoreFormBooleanInput,
        HumanScoreFormCategoricalInput,
        HumanScoreFormStringInput,
        HumanScoreFormNumberInput,
        HumanScoreFormStarsInput,
        HumanScoreFormSliderInput,
        HumanScoreFormJsonInput,
    ] = Field(validation_alias="input")
