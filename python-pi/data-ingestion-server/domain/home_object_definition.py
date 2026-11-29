from dataclasses import dataclass, field
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import AfterValidator, ConfigDict, Field, HttpUrl, StringConstraints, TypeAdapter, field_validator

from .metadata import Metadata

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Color = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^#[0-9a-fA-F]{8}$")]
_url_adapter = TypeAdapter(HttpUrl)


def validate_url(value: str) -> str:
    return str(_url_adapter.validate_python(value))


Url = Annotated[str, AfterValidator(validate_url)]


@dataclass
class ShapeSymbol:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    type: Literal["square", "circle", "star"]
    color: Color


@dataclass
class ImageSymbol:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    type: Literal["image"]
    image: Url


MapSymbol = Annotated[ShapeSymbol | ImageSymbol, Field(discriminator="type")]
_symbol_adapter = TypeAdapter(MapSymbol)


@dataclass
class HomeObjectDefinitionCreationDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    name: Name
    descriptive_image: Url | None = None
    urls: list[Url] = field(default_factory=list)
    description: str | None = None
    symbol: MapSymbol | None = None

    @field_validator("urls")
    @classmethod
    def unique_urls(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Definition URLs must be unique")
        return value


@dataclass
class HomeObjectDefinitionUpdateDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    name: Name | None = None
    descriptive_image: Url | None = None
    urls: list[Url] | None = None
    description: str | None = None
    symbol: MapSymbol | None = None

    @field_validator("name", "urls")
    @classmethod
    def reject_null(cls, value: str | list[str] | None) -> str | list[str]:
        if value is None:
            raise ValueError("name and urls cannot be null")
        if isinstance(value, list) and len(set(value)) != len(value):
            raise ValueError("Definition URLs must be unique")
        return value


@dataclass
class HomeObjectDefinition:
    id: UUID
    name: str
    descriptive_image: str | None
    urls: list[str]
    description: str | None
    symbol: MapSymbol | None
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)


def parse_symbol(value: object) -> MapSymbol | None:
    return _symbol_adapter.validate_python(value) if value is not None else None


class DefinitionInUse(ValueError):
    pass
