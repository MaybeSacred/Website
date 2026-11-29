from dataclasses import dataclass, field
from datetime import date
from typing import ClassVar
from uuid import UUID

from pydantic import ConfigDict, field_validator

from .metadata import Metadata


@dataclass
class PlantCreationDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    home_object_id: UUID
    planted_date: date | None = None
    expected_harvest_date: date | None = None
    notes: str | None = None


@dataclass
class PlantUpdateDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    home_object_id: UUID | None = None
    planted_date: date | None = None
    expected_harvest_date: date | None = None
    notes: str | None = None

    @field_validator("home_object_id")
    @classmethod
    def reject_null(cls, value: UUID | date | None) -> UUID | date:
        if value is None:
            raise ValueError("Plant references cannot be null")
        return value


@dataclass
class Plant:
    id: UUID
    home_object_id: UUID
    planted_date: date | None
    expected_harvest_date: date | None
    notes: str | None
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)


class InvalidPlantReference(ValueError):
    pass
