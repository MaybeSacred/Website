from dataclasses import dataclass, field
from typing import Annotated, ClassVar, TypedDict
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, field_validator

from .metadata import Metadata


@dataclass
class PlantTowerPlantDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    plant_id: UUID


@dataclass
class PlantSlot:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    plants: list[UUID] = field(default_factory=list)


@dataclass
class PlantTowerSection:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    plant_slots: Annotated[list[PlantSlot], Field(max_length=6)] = field(default_factory=list)
    color: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^#[0-9a-fA-F]{8}$")] | None = None


Sections = Annotated[list[PlantTowerSection], Field(max_length=10)]


@dataclass
class PlantTowerCreationDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    parent_home_object: UUID
    sections: Sections = field(default_factory=list)


@dataclass
class PlantTowerUpdateDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    sections: Sections | None = None

    @field_validator("sections")
    @classmethod
    def reject_null_sections(cls, value: Sections | None) -> Sections:
        if value is None:
            raise ValueError("sections cannot be null")
        return value


@dataclass
class PlantTower:
    id: UUID
    parent_home_object: UUID
    sections: Sections
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)


def plant_ids(sections: list[PlantTowerSection]) -> list[UUID]:
    return [plant for section in sections for slot in section.plant_slots for plant in slot.plants]


class PlantTowerSectionJson(TypedDict):
    plant_slots: list[dict[str, list[str]]]
    color: str | None


def sections_to_json(sections: list[PlantTowerSection]) -> list[PlantTowerSectionJson]:
    return [
        {
            "plant_slots": [{"plants": [str(plant) for plant in slot.plants]} for slot in section.plant_slots],
            "color": section.color,
        }
        for section in sections
    ]


class InvalidPlantTower(ValueError):
    pass


class PlantTowerConflict(ValueError):
    pass


class PlantTowerNotFound(LookupError):
    pass
