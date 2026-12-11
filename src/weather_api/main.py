"""FastAPI application and server entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

import uvicorn
from fastapi import Depends, FastAPI
from starlette.concurrency import run_in_threadpool

from weather_api.auth import require_api_key
from weather_api.config import settings
from weather_api.errors import register_error_handlers
from weather_api.locations import get_index
from weather_api.models import Health
from weather_api.routers import (
    admin,
    air_quality,
    astronomy,
    current,
    forecast,
    humidity,
    locations,
    precipitation,
    wind,
)
from weather_api.store import store

VERSION = version("weather-api")

DESCRIPTION = """
Simulated weather for any real city, for practising API testing.

* **Locations** are real (GeoNames data). Pass `location` ("Paris, France", "New York, NY",
  "Tokyo", or a GeoNames id), or `lat` and `lon`.
* **Weather** is fake. A forecast is generated the first time a location and date are
  requested, then kept in memory until the server restarts. Every endpoint reads the same
  stored forecast.
* **`as_of`** simulates another date. A forecast for a later date is derived from the
  previous one with some drift, the way real forecasts change.
* **Auth:** every `/v1` endpoint needs an `X-API-Key` header.
"""


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Build the location index before the server accepts requests.

    Args:
        _: The application.

    Yields:
        Control while the application runs.
    """
    await run_in_threadpool(get_index)
    yield


def create_app() -> FastAPI:
    """Build the FastAPI application.

    Returns:
        The configured application.
    """
    app = FastAPI(
        title="Weather Testing API", version=VERSION, description=DESCRIPTION, lifespan=lifespan
    )
    register_error_handlers(app)

    @app.get("/health", response_model=Health, tags=["health"])
    def health() -> Health:
        """Check that the service is running. No API key needed.

        Returns:
            Service status and store size.
        """
        return Health(
            status="ok",
            version=VERSION,
            stored_forecasts=len(store),
            locations_loaded=len(get_index().by_id),
        )

    secured = [Depends(require_api_key)]
    for module in (locations, current, forecast, precipitation, wind, humidity, air_quality,
                   astronomy, admin):
        app.include_router(module.router, prefix="/v1", dependencies=secured)
    return app


app = create_app()


def run() -> None:
    """Start the server with Uvicorn (one worker, because the store lives in memory)."""
    uvicorn.run("weather_api.main:app", host=settings.host, port=settings.port, workers=1)
