from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["PatchDatasetVersionRequest"]


class PatchDatasetVersionRequest(BaseModel):
    """
    PatchDatasetVersionRequest model
        Request body for PATCH /datasets/{dataset_id}/versions/{dataset_version}
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    label: Optional[str] = Field(validation_alias="label")
