# def main():
#     print("Hello from example!")


# if __name__ == "__main__":
#     main()
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from .routers import data_ingestion, devices, groups, home_objects, home_object_definitions, libraries, plant_towers, plants#, camera
from fastapi.middleware.cors import CORSMiddleware
from .postgres_data import initialize_database

# Define the list of origins that are allowed to make cross-origin requests
origins = [
    "http://127.0.0.1:8081",  # Example front-end development server
    "http://localhost:8081",  # Example front-end development server
    "http://localhost:8080", 
    "http://localhost:5173", 
    "http://localhost:4173", 
    #"https://your-frontend-domain.com",
    # You can add more origins as needed
]

tags_metadata = [
    {
        "name": "plants",
        "description": "Plants linked to home objects, with planting and harvest dates.",
    },
    {
        "name": "home-object-definitions",
        "description": "Reusable home object descriptions, links, images, and map symbols.",
    },
    {
        "name": "plant-towers",
        "description": "Plant towers, sections, slots, and their existing plant associations.",
    },
    {
        "name": "libraries",
        "description": "Libraries, document metadata, and uploaded images.",
    },
    {
        "name": "home-objects",
        "description": "Operations for main home objects.",
    },
    {
        "name": "groups",
        "description": "Named groups of points.",
    },
    {
        "name": "devices",
        "description": "Manage devices. These are a special type of home object that can ingest data.",
    },
    {
        "name": "data-ingestion",
        "description": "Ingest data from various sensors and devices.",
    },
]

@asynccontextmanager
async def lifespan(app: FastAPI):
    await initialize_database()
    yield


app = FastAPI(
    lifespan=lifespan,
    openapi_tags=tags_metadata,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,         # Allows specified origins
    allow_credentials=True,        # Allows cookies/authorization headers to be included in requests
    allow_methods=["*"],           # Allows all methods (GET, POST, PUT, DELETE, etc.)
    allow_headers=["*"],           # Allows all headers
)

api = APIRouter(prefix="/api")
api.include_router(data_ingestion.router)
api.include_router(devices.router)
api.include_router(home_objects.router)
api.include_router(home_object_definitions.router)
api.include_router(groups.router)
api.include_router(libraries.router)
api.include_router(plant_towers.router)
api.include_router(plants.router)
#app.include_router(camera.router)

someData: dict[int, str] = {}

@api.get("/")
async def root():
    return {"message": "Hello World"}

# def Packet:
#     { "value": str }

@api.post("/items/{item_id}")
async def addItem(item_id: int): #, data: { "value": str }
    return {"item_id": item_id} #someData[id]


app.include_router(api)