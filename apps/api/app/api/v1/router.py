from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    ai,
    assets,
    auth,
    capture_sets,
    collaboration,
    health,
    library,
    materials,
    package,
    personal_assets,
    projects,
    reconstruction,
    representations,
    scenes,
    templates,
    versions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(assets.router)
api_router.include_router(capture_sets.router)
api_router.include_router(reconstruction.router)
api_router.include_router(representations.router)
api_router.include_router(scenes.router)
api_router.include_router(library.router)
api_router.include_router(materials.router)
api_router.include_router(templates.router)
api_router.include_router(ai.router)
api_router.include_router(personal_assets.router)
api_router.include_router(versions.router)
api_router.include_router(package.router)
api_router.include_router(collaboration.router)
