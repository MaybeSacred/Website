from contextlib import contextmanager
from typing import Annotated, Iterator
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import Response

from .. import plant_tower_data as storage
from ..domain.plant import Plant
from ..domain.plant_tower import (
    InvalidPlantTower, PlantTower, PlantTowerConflict,
    PlantTowerCreationDto, PlantTowerNotFound, PlantTowerUpdateDto, PlantTowerPlantDto,
)

router = APIRouter(prefix="/plant-towers", tags=["plant-towers"])
Index = Annotated[int, Path(ge=0)]


@contextmanager
def tower_errors() -> Iterator[None]:
    try:
        yield
    except PlantTowerNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InvalidPlantTower as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PlantTowerConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/")
async def read_towers() -> list[PlantTower]:
    return await storage.read_plant_towers()


@router.post("/", status_code=201)
async def create_tower(data: PlantTowerCreationDto) -> PlantTower:
    with tower_errors():
        return await storage.create_plant_tower(data)


@router.get("/{tower_id}")
async def read_tower(tower_id: UUID) -> PlantTower:
    with tower_errors():
        return await storage.read_plant_tower(tower_id)


@router.patch("/{tower_id}")
async def update_tower(tower_id: UUID, data: PlantTowerUpdateDto) -> PlantTower:
    with tower_errors():
        return await storage.update_plant_tower(tower_id, data)


@router.delete("/{tower_id}", status_code=204)
async def delete_tower(tower_id: UUID) -> Response:
    with tower_errors():
        await storage.delete_plant_tower(tower_id)
    return Response(status_code=204)


@router.post("/{tower_id}/sections/{section_index}/slots/{slot_index}/plants", status_code=201)
async def add_plant(
    tower_id: UUID, section_index: Index, slot_index: Index, data: PlantTowerPlantDto,
) -> Plant:
    with tower_errors():
        return await storage.add_plant(tower_id, section_index, slot_index, data.plant_id)


@router.delete("/{tower_id}/sections/{section_index}/slots/{slot_index}/plants/{plant_id}", status_code=204)
async def remove_plant(tower_id: UUID, section_index: Index, slot_index: Index, plant_id: UUID) -> Response:
    with tower_errors():
        await storage.remove_plant(tower_id, section_index, slot_index, plant_id)
    return Response(status_code=204)
