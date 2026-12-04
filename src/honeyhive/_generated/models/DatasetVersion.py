from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

__all__ = ["DatasetVersion"]


class DatasetVersion(BaseModel):
    """
    DatasetVersion model
    """

    model_config = {
        "populate_by_name": True,
        "validate_assignment": True,
        "extra": "allow",
        "protected_namespaces": (),
    }

    dataset_id: str = Field(validation_alias="dataset_id")

    version: int = Field(validation_alias="version")

    added: int = Field(validation_alias="added")

    edited: int = Field(validation_alias="edited")

    removed: int = Field(validation_alias="removed")

    created_at: str = Field(validation_alias="created_at")

    created_by_actor_type: Optional[str] = Field(
        validation_alias="created_by_actor_type"
    )

    created_by_actor_id: Optional[str] = Field(validation_alias="created_by_actor_id")

    label: Optional[str] = Field(validation_alias="label")
