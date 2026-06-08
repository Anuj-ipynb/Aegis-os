from fastapi import FastAPI
from app.core.config import settings
from app.api.v1.endpoints import targets
from app.core.database import Base, engine

app = FastAPI(title=settings.PROJECT_NAME, version="1.0.0")

@app.on_event("startup")
async def startup_event():
    # Automatically bootstrap schemas inside local DB instances for testing runs
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

app.include_router(targets.router, prefix="/api/v1/targets", tags=["Infrastructure Targets Architecture Plane"])

@app.get("/healthz")
def health_check():
    return {"status": "operational"}