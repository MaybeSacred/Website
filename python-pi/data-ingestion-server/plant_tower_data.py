from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from . import postgres_data as storage
from .domain.plant import Plant
from .plant_data import PLANT_COLUMNS, map_row_to_plant
from .domain.plant_tower import (
    InvalidPlantTower, PlantSlot, PlantTower, PlantTowerConflict,
    PlantTowerCreationDto, PlantTowerNotFound, PlantTowerSection,
    PlantTowerUpdateDto, plant_ids, sections_to_json,
)


@asynccontextmanager
async def tower_transaction() -> AsyncIterator[psycopg.AsyncConnection[dict[str, Any]]]:
    try:
        async with await storage._connect() as connection:
            await connection.execute("LOCK TABLE home_objects IN SHARE ROW EXCLUSIVE MODE;")
            await connection.execute("LOCK TABLE plants IN SHARE ROW EXCLUSIVE MODE;")
            yield connection
    except psycopg.errors.UniqueViolation as error:
        if error.diag.constraint_name != "plant_towers_parent_home_object_key":
            raise
        raise PlantTowerConflict("The parent already has a tower") from error
    except psycopg.errors.ForeignKeyViolation as error:
        if error.diag.constraint_name not in ("devices_home_object_id_fkey", "plant_towers_parent_home_object_fkey"):
            raise
        raise PlantTowerConflict("The home object is still referenced by a device or tower") from error


def map_row_to_tower(row: dict[str, Any]) -> PlantTower:
    return PlantTower(
        id=row["id"], parent_home_object=row["parent_home_object"],
        sections=storage.map_tower_sections(row["sections"]),
        metadata=storage.map_row_to_metadata(row),
    )


async def read_plant_towers() -> list[PlantTower]:
    async with await storage._connect() as connection:
        cursor = await connection.execute("SELECT * FROM plant_towers ORDER BY created_date, id;")
        return [map_row_to_tower(row) for row in await cursor.fetchall()]


async def get_tower(connection: psycopg.AsyncConnection[dict[str, Any]], id: UUID) -> PlantTower:
    cursor = await connection.execute("SELECT * FROM plant_towers WHERE id = %s;", (id,))
    row = await cursor.fetchone()
    if row is None:
        raise PlantTowerNotFound("Plant tower not found")
    return map_row_to_tower(row)


async def read_plant_tower(id: UUID) -> PlantTower:
    async with await storage._connect() as connection:
        return await get_tower(connection, id)


def validate_sections(sections: list[PlantTowerSection]) -> None:
    if len(sections) > 10 or any(len(section.plant_slots) > 6 for section in sections):
        raise InvalidPlantTower("A tower supports at most 10 sections and 6 plant slots per section")
    ids = plant_ids(sections)
    if len(set(ids)) != len(ids):
        raise InvalidPlantTower("A plant may occupy only one slot in a tower")


async def create_plant_tower(data: PlantTowerCreationDto) -> PlantTower:
    validate_sections(data.sections)
    async with tower_transaction() as connection:
        await validate_plant_references(connection, data.sections)
        cursor = await connection.execute("SELECT id FROM home_objects WHERE id = %s;", (data.parent_home_object,))
        if await cursor.fetchone() is None:
            raise InvalidPlantTower("Parent home object not found")
        cursor = await connection.execute(
            "INSERT INTO plant_towers (id, parent_home_object, sections) VALUES (%s, %s, %s) RETURNING *;",
            (uuid4(), data.parent_home_object, Jsonb(sections_to_json(data.sections))),
        )
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("Plant tower insert did not return a row")
        return map_row_to_tower(row)


async def save_sections(connection: psycopg.AsyncConnection[dict[str, Any]], tower: PlantTower) -> PlantTower:
    cursor = await connection.execute(
        "UPDATE plant_towers SET sections = %s WHERE id = %s RETURNING *;",
        (Jsonb(sections_to_json(tower.sections)), tower.id),
    )
    row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("Plant tower update did not return a row")
    return map_row_to_tower(row)


async def validate_plant_references(
    connection: psycopg.AsyncConnection[dict[str, Any]], sections: list[PlantTowerSection],
) -> None:
    ids = plant_ids(sections)
    if not ids:
        return
    cursor = await connection.execute(
        "SELECT id FROM plants WHERE id = ANY(%s::uuid[]);", (ids,),
    )
    missing = set(ids) - {row["id"] for row in await cursor.fetchall()}
    if missing:
        raise InvalidPlantTower(f"Plants not found: {', '.join(sorted(str(id) for id in missing))}")


async def update_plant_tower(id: UUID, data: PlantTowerUpdateDto) -> PlantTower:
    async with tower_transaction() as connection:
        tower = await get_tower(connection, id)
        if data.sections is None:
            return tower
        validate_sections(data.sections)
        await validate_plant_references(connection, data.sections)
        tower.sections = data.sections
        return await save_sections(connection, tower)


async def delete_plant_tower(id: UUID) -> None:
    async with tower_transaction() as connection:
        await get_tower(connection, id)
        await connection.execute("DELETE FROM plant_towers WHERE id = %s;", (id,))


def get_slot(tower: PlantTower, section_index: int, slot_index: int) -> PlantSlot:
    if not 0 <= section_index < len(tower.sections):
        raise PlantTowerNotFound("Plant tower section not found")
    slots = tower.sections[section_index].plant_slots
    if not 0 <= slot_index < len(slots):
        raise PlantTowerNotFound("Plant slot not found")
    return slots[slot_index]


async def add_plant(
    id: UUID, section_index: int, slot_index: int, plant_id: UUID,
) -> Plant:
    async with tower_transaction() as connection:
        tower = await get_tower(connection, id)
        slot = get_slot(tower, section_index, slot_index)
        cursor = await connection.execute(f"SELECT {PLANT_COLUMNS} FROM plants WHERE id = %s;", (plant_id,))
        row = await cursor.fetchone()
        if row is None:
            raise InvalidPlantTower("Plant not found")
        slot.plants.append(plant_id)
        validate_sections(tower.sections)
        await save_sections(connection, tower)
        return map_row_to_plant(row)


async def remove_plant(id: UUID, section_index: int, slot_index: int, plant_id: UUID) -> None:
    async with tower_transaction() as connection:
        tower = await get_tower(connection, id)
        slot = get_slot(tower, section_index, slot_index)
        if plant_id not in slot.plants:
            raise PlantTowerNotFound("Plant not found in this slot")
        slot.plants.remove(plant_id)
        await save_sections(connection, tower)
