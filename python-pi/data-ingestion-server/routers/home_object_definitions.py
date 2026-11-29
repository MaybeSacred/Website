from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import Response

from .. import home_object_definition_data as storage
from ..domain.home_object_definition import (
    DefinitionInUse, HomeObjectDefinition, HomeObjectDefinitionCreationDto, HomeObjectDefinitionUpdateDto,
)
from .libraries import read_uploaded_image

router = APIRouter(prefix="/home-object-definitions", tags=["home-object-definitions"])


def require_found(value: HomeObjectDefinition | None) -> HomeObjectDefinition:
    if value is None:
        raise HTTPException(status_code=404, detail="Home object definition not found")
    return value


@router.get("/")
async def read_definitions() -> list[HomeObjectDefinition]:
    return await storage.read_definitions()


@router.post("/", status_code=201)
async def create_definition(data: HomeObjectDefinitionCreationDto) -> HomeObjectDefinition:
    return await storage.create_definition(data)


@router.get("/{definition_id}")
async def read_definition(definition_id: UUID) -> HomeObjectDefinition:
    return require_found(await storage.read_definition(definition_id))


@router.patch("/{definition_id}")
async def update_definition(
    definition_id: UUID, data: HomeObjectDefinitionUpdateDto, request: Request,
) -> HomeObjectDefinition:
    return require_found(await storage.update_definition(
        definition_id, data, updated_fields=set(await request.json()),
    ))


@router.delete("/{definition_id}", status_code=204)
async def delete_definition(definition_id: UUID) -> Response:
    try:
        if not await storage.delete_definition(definition_id):
            raise HTTPException(status_code=404, detail="Home object definition not found")
    except DefinitionInUse as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(status_code=204)


@router.put("/{definition_id}/symbol-image")
async def upload_symbol_image(definition_id: UUID, image: UploadFile, request: Request) -> HomeObjectDefinition:
    require_found(await storage.read_definition(definition_id))
    data, media_type = await read_uploaded_image(image)
    return require_found(await storage.write_symbol_image(
        definition_id, data, media_type,
        str(request.url_for("get_definition_symbol_image", definition_id=str(definition_id))),
    ))


@router.get("/{definition_id}/symbol-image", name="get_definition_symbol_image")
async def get_symbol_image(definition_id: UUID) -> Response:
    image = await storage.read_symbol_image(definition_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Definition symbol image not found")
    return Response(content=image[0], media_type=image[1], headers={"Cache-Control": "no-cache"})


@router.put("/{definition_id}/descriptive-image")
async def upload_descriptive_image(definition_id: UUID, image: UploadFile, request: Request) -> HomeObjectDefinition:
    require_found(await storage.read_definition(definition_id))
    data, media_type = await read_uploaded_image(image)
    return require_found(await storage.write_definition_image(
        definition_id, data, media_type,
        str(request.url_for("get_definition_descriptive_image", definition_id=str(definition_id))),
        "descriptive",
    ))


@router.get("/{definition_id}/descriptive-image", name="get_definition_descriptive_image")
async def get_descriptive_image(definition_id: UUID) -> Response:
    image = await storage.read_definition_image(definition_id, "descriptive")
    if image is None:
        raise HTTPException(status_code=404, detail="Definition descriptive image not found")
    return Response(content=image[0], media_type=image[1], headers={"Cache-Control": "no-cache"})
