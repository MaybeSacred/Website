from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from .. import plant_data as storage
from ..domain.plant import InvalidPlantReference, Plant, PlantCreationDto, PlantUpdateDto

router = APIRouter(prefix="/plants", tags=["plants"])


def require_found(value: Plant | None) -> Plant:
    if value is None:
        raise HTTPException(status_code=404, detail="Plant not found")
    return value


@router.get("/")
async def read_plants() -> list[Plant]:
    return await storage.read_plants()


@router.post("/", status_code=201)
async def create_plant(data: PlantCreationDto) -> Plant:
    try:
        return await storage.create_plant(data)
    except InvalidPlantReference as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{plant_id}")
async def read_plant(plant_id: UUID) -> Plant:
    return require_found(await storage.read_plant(plant_id))


@router.patch("/{plant_id}")
async def update_plant(plant_id: UUID, data: PlantUpdateDto, request: Request) -> Plant:
    try:
        return require_found(await storage.update_plant(
            plant_id, data, updated_fields=set(await request.json()),
        ))
    except InvalidPlantReference as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{plant_id}", status_code=204)
async def delete_plant(plant_id: UUID) -> Response:
    if not await storage.delete_plant(plant_id):
        raise HTTPException(status_code=404, detail="Plant not found")
    return Response(status_code=204)
