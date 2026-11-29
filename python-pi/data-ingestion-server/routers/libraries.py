from io import BytesIO
import logging
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pytesseract import TesseractNotFoundError
from starlette.concurrency import run_in_threadpool

from .. import library_data as storage
from ..apple_vision import (
    VisionUnavailableError, extract_page_result_from_bytes as extract_apple_page_result_from_bytes,
)
from ..ocr import extract_text_from_bytes
from ..trocr import extract_page_result_from_bytes
from ..domain.library import (
    Document, DocumentCreationDto, DocumentUpdateDto,
    Library, LibraryCreationDto, LibraryDetail, LibraryUpdateDto, ImagePreviewResult,
)

router = APIRouter(prefix="/libraries", tags=["libraries"])
MAX_IMAGE_BYTES = 10 * 1024 * 1024
logger = logging.getLogger(__name__)


def require_found[T](value: T | None, kind: str) -> T:
    if value is None:
        raise HTTPException(status_code=404, detail=f"{kind} not found")
    return value


@router.get("/")
async def read_libraries() -> list[Library]:
    return await storage.read_libraries()


@router.post("/", status_code=201)
async def create_library(data: LibraryCreationDto) -> Library:
    return await storage.create_library(data)


@router.get("/{library_id}")
async def read_library(library_id: UUID) -> LibraryDetail:
    library = require_found(await storage.read_library(library_id), "Library")
    return LibraryDetail(
        id=library.id, name=library.name, creation_date=library.creation_date,
        metadata=library.metadata, documents=await storage.read_documents(library_id)
    )


@router.patch("/{library_id}")
async def update_library(library_id: UUID, data: LibraryUpdateDto) -> Library:
    return require_found(await storage.update_library(library_id, data), "Library")


@router.delete("/{library_id}", status_code=204)
async def delete_library(library_id: UUID) -> Response:
    if not await storage.delete_library(library_id):
        raise HTTPException(status_code=404, detail="Library not found")
    return Response(status_code=204)


@router.get("/{library_id}/documents/")
async def read_documents(library_id: UUID) -> list[Document]:
    require_found(await storage.read_library(library_id), "Library")
    return await storage.read_documents(library_id)


@router.post("/{library_id}/documents/", status_code=201)
async def create_document(library_id: UUID, data: DocumentCreationDto) -> Document:
    return require_found(await storage.create_document(library_id, data), "Library")


@router.get("/{library_id}/documents/{document_id}")
async def read_document(library_id: UUID, document_id: UUID) -> Document:
    return require_found(await storage.read_document(library_id, document_id), "Document")


@router.patch("/{library_id}/documents/{document_id}")
async def update_document(
    library_id: UUID, document_id: UUID, data: DocumentUpdateDto, request: Request,
) -> Document:
    return require_found(
        await storage.update_document(
            library_id, document_id, data, updated_fields=set(await request.json())
        ), "Document"
    )


@router.delete("/{library_id}/documents/{document_id}", status_code=204)
async def delete_document(library_id: UUID, document_id: UUID) -> Response:
    if not await storage.delete_document(library_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")
    return Response(status_code=204)


def image_media_type(data: bytes) -> str:
    try:
        with BytesIO(data) as stream, Image.open(stream) as image:
            media_type = Image.MIME.get(image.format) if image.format else None
            image.verify()
        with BytesIO(data) as stream, Image.open(stream) as image:
            image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise HTTPException(status_code=422, detail="Invalid image upload") from error
    if media_type is None:
        raise HTTPException(status_code=422, detail="Unsupported image format")
    return media_type


async def read_uploaded_image(image: UploadFile) -> tuple[bytes, str]:
    try:
        data = await image.read(MAX_IMAGE_BYTES + 1)
    finally:
        await image.close()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 10 MiB")
    media_type = await run_in_threadpool(image_media_type, data)
    return data, media_type


@router.post("/{library_id}/documents/{document_id}/image/preview")
async def preview_image(
    library_id: UUID, document_id: UUID, image: UploadFile,
    rotation: int = Form(0),
) -> ImagePreviewResult:
    if rotation not in (-90, 0, 90, 180):
        raise HTTPException(status_code=422, detail="Rotation must be -90, 0, 90, or 180")
    require_found(await storage.read_document(library_id, document_id), "Document")
    data, _ = await read_uploaded_image(image)
    try:
        ocr_text = await run_in_threadpool(extract_text_from_bytes, data, rotation=rotation)
        detection = await run_in_threadpool(
            extract_page_result_from_bytes, data, rotation=rotation
        )
    except TesseractNotFoundError as error:
        logger.exception("Tesseract is unavailable for document %s", document_id)
        raise HTTPException(status_code=503, detail="OCR service unavailable") from error
    except (RuntimeError, OSError, ValueError, TypeError) as error:
        logger.exception("OCR failed for document %s", document_id)
        raise HTTPException(status_code=500, detail="Document OCR failed") from error
    return ImagePreviewResult(ocr_text=ocr_text, detection=detection)


@router.post("/{library_id}/documents/{document_id}/image/preview/apple")
async def preview_apple_image(
    library_id: UUID, document_id: UUID, image: UploadFile,
    rotation: int = Form(0),
) -> ImagePreviewResult:
    return await _preview_apple_image(library_id, document_id, image, rotation=rotation)


@router.post("/{library_id}/documents/{document_id}/image/preview/apple/easyocr")
async def preview_easyocr_apple_image(
    library_id: UUID, document_id: UUID, image: UploadFile,
    rotation: int = Form(0),
) -> ImagePreviewResult:
    return await _preview_apple_image(
        library_id, document_id, image, rotation=rotation, detect_regions=True
    )


async def _preview_apple_image(
    library_id: UUID, document_id: UUID, image: UploadFile,
    *, rotation: int, detect_regions: bool = False,
) -> ImagePreviewResult:
    if rotation not in (-90, 0, 90, 180):
        raise HTTPException(status_code=422, detail="Rotation must be -90, 0, 90, or 180")
    require_found(await storage.read_document(library_id, document_id), "Document")
    data, _ = await read_uploaded_image(image)
    try:
        if detect_regions:
            detection = await run_in_threadpool(
                extract_apple_page_result_from_bytes, data, rotation=rotation, detect_regions=True
            )
        else:
            detection = await run_in_threadpool(
                extract_apple_page_result_from_bytes, data, rotation=rotation
            )
    except VisionUnavailableError as error:
        logger.exception("Apple Vision is unavailable for document %s", document_id)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except (RuntimeError, OSError, ValueError, TypeError) as error:
        logger.exception("Apple Vision OCR failed for document %s", document_id)
        raise HTTPException(status_code=500, detail="Apple Vision OCR failed") from error
    return ImagePreviewResult(ocr_text=detection["text"], detection=detection)


@router.put("/{library_id}/documents/{document_id}/image")
async def upload_image(
    library_id: UUID, document_id: UUID, image: UploadFile, request: Request,
    ocr_text: str | None = Form(None),
) -> Document:
    require_found(await storage.read_document(library_id, document_id), "Document")
    data, media_type = await read_uploaded_image(image)
    if ocr_text is None and "ocr_text" in await request.form():
        ocr_text = ""
    return require_found(
        await storage.write_document_image(
            library_id, document_id, data, media_type, ocr_text=ocr_text
        ),
        "Document",
    )


@router.get("/{library_id}/documents/{document_id}/image")
async def download_image(library_id: UUID, document_id: UUID) -> Response:
    data, media_type = require_found(
        await storage.read_document_image(library_id, document_id), "Document image"
    )
    return Response(
        content=data, media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{library_id}/documents/{document_id}/image", status_code=204)
async def delete_image(library_id: UUID, document_id: UUID) -> Response:
    require_found(
        await storage.write_document_image(library_id, document_id, None, None),
        "Document",
    )
    return Response(status_code=204)
