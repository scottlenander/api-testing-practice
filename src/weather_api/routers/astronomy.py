"""Sunrise, sunset and day length, calculated from real coordinates."""

from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import elevation, noon, sunrise, sunset
from fastapi import APIRouter, Depends, Query

from weather_api.deps import local_today, location_out, resolve_location
from weather_api.errors import validation_error
from weather_api.locations import Location
from weather_api.models import AstronomyResponse

router = APIRouter(tags=["astronomy"])


def _hms(seconds: int) -> str:
    """Format a duration as ``HH:MM:SS``.

    Args:
        seconds: Duration in seconds.

    Returns:
        The formatted duration.
    """
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


@router.get("/astronomy", response_model=AstronomyResponse)
def astronomy(
    location: Annotated[Location, Depends(resolve_location)],
    on: Annotated[
        date | None,
        Query(
            alias="date",
            description="Local date (YYYY-MM-DD). Defaults to today at the location. "
            "Must be within 365 days of today.",
        ),
    ] = None,
) -> AstronomyResponse:
    """Get sunrise, sunset, solar noon and day length for a local date.

    Times are in the location's local time zone. During polar night or midnight sun,
    ``sunrise`` and ``sunset`` are null and ``polar`` says which applies.

    Args:
        location: The resolved location.
        on: Local date; defaults to today.

    Returns:
        The sun times for the date.

    Raises:
        ApiError: 422 if the date is out of range.
    """
    tz = ZoneInfo(location.timezone)
    today = local_today(location)
    day = on or today
    if abs((day - today).days) > 365:
        raise validation_error("'date' must be within 365 days of today.", "date")

    observer = Observer(latitude=location.latitude, longitude=location.longitude)
    solar_noon = noon(observer, day).astimezone(tz)
    polar = None
    try:
        rise = sunrise(observer, day).astimezone(tz)
        set_ = sunset(observer, day).astimezone(tz)
        length = int((set_ - rise).total_seconds())
    except ValueError:
        rise = set_ = None
        up = elevation(observer, solar_noon) > 0
        polar = "midnight_sun" if up else "polar_night"
        length = int(timedelta(days=1).total_seconds()) if up else 0

    def _trim(value: datetime | None) -> datetime | None:
        return value.replace(microsecond=0) if value else None

    return AstronomyResponse(
        location=location_out(location),
        date=day,
        sunrise=_trim(rise),
        sunset=_trim(set_),
        solar_noon=solar_noon.replace(microsecond=0),
        day_length_seconds=length,
        day_length=_hms(length),
        polar=polar,
    )
