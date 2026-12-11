"""Manage the in-memory forecast store."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from weather_api.deps import (
    check_date_range,
    forecast_meta,
    local_today,
    location_out,
    resolve_location,
)
from weather_api.locations import Location, get_index
from weather_api.errors import ApiError
from weather_api.models import DeleteResult, StoredForecast, StoredForecastList
from weather_api.store import store

router = APIRouter(prefix="/admin/forecasts", tags=["admin"])


@router.get("", response_model=StoredForecastList)
def list_forecasts() -> StoredForecastList:
    """List every forecast held in memory.

    Returns:
        The stored forecasts.
    """
    items = [
        StoredForecast(location=location_out(s.location), forecast=forecast_meta(s))
        for s in store.list()
    ]
    return StoredForecastList(count=len(items), forecasts=items)


@router.delete("", response_model=DeleteResult)
def clear_forecasts(
    location: Annotated[
        str | None,
        Query(description="Only clear this location's forecasts. Omit to clear everything."),
    ] = None,
) -> DeleteResult:
    """Delete stored forecasts, so the next request generates new ones.

    Args:
        location: Optional location to limit the deletion to.

    Returns:
        How many forecasts were deleted.

    Raises:
        ApiError: 404 if ``location`` does not resolve.
    """
    if location is None:
        return DeleteResult(deleted=store.clear())
    found = get_index().resolve(location)
    if found is None:
        raise ApiError(404, "location_not_found", f"No location matches '{location}'.")
    return DeleteResult(deleted=store.clear(found.id))


@router.post("/regenerate", response_model=StoredForecast)
def regenerate_forecast(
    location: Annotated[Location, Depends(resolve_location)],
    as_of: Annotated[
        date | None, Query(description="Issue date to regenerate. Defaults to today.")
    ] = None,
) -> StoredForecast:
    """Publish a revised forecast, as if the weather provider had issued an update.

    The new forecast starts from the existing one plus random drift. Its ``forecast_id``
    changes and its ``revision`` increases.

    Args:
        location: The resolved location.
        as_of: Issue date; defaults to today at the location.

    Returns:
        The new forecast's metadata.
    """
    issue_date = as_of or local_today(location)
    check_date_range(issue_date, location, "as_of")
    snap = store.regenerate(location, issue_date)
    return StoredForecast(location=location_out(location), forecast=forecast_meta(snap))
