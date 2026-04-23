"""
Quayt - Intelligent Port Operating System
Main FastAPI Application

"Type IMO. We handle the rest."
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import vessels
from app.routes import tariff
from app.routes import customers
from app.routes import calculations


# Create FastAPI instance
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Intelligence that moves ports.",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware (for frontend access later)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(vessels.router)
app.include_router(tariff.router)
app.include_router(customers.router)
app.include_router(calculations.router)


@app.get("/")
async def root():
    """Welcome endpoint."""
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "tagline": "Intelligence that moves ports.",
        "status": "operational",
        "docs": "/docs",
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@app.get("/config")
async def get_config():
    """Returns current configuration (safe values only)."""
    return {
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "debug": settings.DEBUG,
        "default_port": {
            "name": settings.DEFAULT_PORT_NAME,
            "lat": settings.DEFAULT_PORT_LAT,
            "lng": settings.DEFAULT_PORT_LNG,
            "geofence_radius_nm": settings.GEOFENCE_RADIUS_NM,
        },
        "ais_stream_configured": bool(settings.AISSTREAM_API_KEY),
    }