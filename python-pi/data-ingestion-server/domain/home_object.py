from datetime import datetime
from typing import Optional
from uuid import UUID
from dataclasses import dataclass, field
from .metadata import Metadata
from pandas import Timestamp


@dataclass
class Vector3Dto:
    x: float
    y: float
    z: float

@dataclass
class QuaternionDto:
    x: float
    y: float
    z: float
    w: float

@dataclass
class HomeObjectCreationDto:
    name: str
    tags: list[str]
    user_data: dict[str, str]
    location: Vector3Dto
    orientation: QuaternionDto
    child_home_objects: list[UUID] = field(default_factory=list)
    definition_id: UUID | None = None

@dataclass
class HomeObjectUpdateDto:
    name: Optional[str] = None
    tags: Optional[list[str]] = None
    user_data: Optional[dict[str, str]] = None
    location: Optional[Vector3Dto] = None
    orientation: Optional[QuaternionDto] = None
    child_home_objects: Optional[list[UUID]] = None
    definition_id: UUID | None = None

@dataclass
class HomeObject:
    id: UUID
    name: str
    creation_date: Timestamp
    tags: list[str]
    user_data: dict[str, str]
    location: Vector3Dto
    orientation: QuaternionDto
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)
    child_home_objects: list[UUID] = field(default_factory=list, kw_only=True)
    definition_id: UUID | None = field(default=None, kw_only=True)


class InvalidHomeObjectComposition(ValueError):
    pass


class InvalidHomeObjectDefinition(ValueError):
    pass