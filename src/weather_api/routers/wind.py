"""Wind."""

from typing import Annotated

from fastapi import APIRouter, Query

from weather_api import units as u
from weather_api.deps import Context, cardinal, check_hours
from weather_api.generator import HourRecord
from weather_api.models import WindOut, WindResponse
from weather_api.units import Units

router = APIRouter(tags=["wind"])


def _wind(h: HourRecord, units: Units) -> WindOut:
    """Convert an hourly record to a wind entry.

    Args:
        h: The hourly record.
        units: Requested unit system.

    Returns:
        The wind entry.
    """
    return WindOut(
        time=h.time,
        speed=u.speed(h.wind_kph, units),
        gust=round(h.gust_kph, 1),
        direction=int(h.wind_deg),
        direction_cardinal=cardinal(h.wind_deg),
    )


@router.get("/wind", response_model=WindResponse)
def wind(
    ctx: Context,
    hours: Annotated[
        int, Query(description="Number of hourly entries, from the current hour (1–48).")
    ] = 12,
) -> WindResponse:
    """Get the current wind and an hourly wind forecast.

    Args:
        ctx: Request context with location, forecast and units.
        hours: Number of hourly entries.

    Returns:
        Current and hourly wind.
    """
    check_hours(hours, 48)
    window = ctx.snapshot.hours[ctx.index : ctx.index + hours]
    return WindResponse(
        **ctx.envelope(),
        current=_wind(window[0], ctx.units),
        hourly=[_wind(h, ctx.units) for h in window],
    )
