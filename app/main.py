"""
Quayt - Terminal Operating System
Main FastAPI application.
"""

from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.routes import vessels
from app.routes import tariff
from app.routes import customers
from app.routes import calculations
from app.routes import ui
from app.routes import manifests
from app.routes import containers
from app.routes import services

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[Quayt] Starting up...")
    init_db()
    print("[Quayt] Ready!")
    yield
    print("[Quayt] Shutting down...")


app = FastAPI(
    title="Quayt",
    description="Intelligence that moves ports.",
    version="0.3.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files (CSS, JS, images)
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)

# API routes
app.include_router(vessels.router)
app.include_router(tariff.router)
app.include_router(customers.router)
app.include_router(calculations.router)

# Web UI
app.include_router(ui.router)
app.include_router(manifests.router)
app.include_router(containers.router)
app.include_router(services.router)

@app.get("/health")
def health_check():
    return {"status": "ok", "app": "Quayt"}