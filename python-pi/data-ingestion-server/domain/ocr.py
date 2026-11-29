from typing import NotRequired, TypedDict


class ImageSlice(TypedDict):
    media_type: str
    encoding: str
    data: str
    width: int
    height: int


class SectionResult(TypedDict):
    confidence: NotRequired[float]
    polygon: list[list[float]]
    image: ImageSlice
    text: str


class PageResult(TypedDict):
    source_image: NotRequired[ImageSlice]
    rotation: int
    width: int
    height: int
    sections: list[SectionResult]
    text: str
