from dataclasses import dataclass, field
from .metadata import Metadata
from .ocr import PageResult
from datetime import datetime
from typing import Annotated, ClassVar
from uuid import UUID

from pydantic import ConfigDict, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


@dataclass
class LibraryCreationDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    name: Name


@dataclass
class LibraryUpdateDto:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    name: Name | None = None

    @field_validator("name")
    @classmethod
    def reject_null_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("name cannot be null")
        return value


@dataclass
class DocumentCreationDto(LibraryCreationDto):
    description: str | None = None
    ocr_text: str | None = None


@dataclass
class DocumentUpdateDto(LibraryUpdateDto):
    description: str | None = None
    ocr_text: str | None = None


@dataclass
class Library:
    id: UUID
    name: str
    creation_date: datetime
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)


@dataclass
class Document:
    id: UUID
    library_id: UUID
    name: str
    creation_date: datetime
    description: str | None
    ocr_text: str | None
    has_image: bool
    metadata: Metadata = field(default_factory=Metadata.now, kw_only=True)


@dataclass
class LibraryDetail(Library):
    documents: list[Document]


@dataclass
class ImagePreviewResult:
    ocr_text: str
    detection: PageResult
