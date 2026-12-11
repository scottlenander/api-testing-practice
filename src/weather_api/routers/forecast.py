"""Hourly and daily forecasts."""

from typing import Annotated

from fastapi import APIRouter, Query

from weather_api import units as u
from weather_api.deps import Context
from weather_api.errors import validation_error
from weather_api.generator import DaySummary
from weather_api.models import DailyResponse, DayOut, HourlyResponse, HourOut
from weather_api.units import Units

router = APIRouter(prefix="/forecast", tags=["forecast"])

MAX_HOURLY_HOURS = 48


@router.get("/hourly", response_model=HourlyResponse)
def hourly_forecast(
    ctx: Context,
    hours: Annotated[
        int, Query(description="Number of hours to return, from the current hour (1–48).")
    ] = 24,
) -> HourlyResponse:
    """Get the hourly forecast, starting from the current local hour.

    Args:
        ctx: Request context with location, forecast and units.
        hours: Number of hourly entries to return.

    Returns:
        The hourly forecast.

    Raises:
        ApiError: 422 if ``hours`` is out of range.
    """
    if not 1 <= hours < MAX_HOURLY_HOURS:
        raise validation_error(f"'hours' must be between 1 and {MAX_HOURLY_HOURS}.", "hours")
    units = ctx.units
    entries = [
        HourOut(
            time=h.time,
            temperature=u.temperature(h.temp_c, units),
            feels_like=u.temperature(h.feels_like_c, units),
            condition=h.condition,
            humidity=int(h.humidity),
            precipitation_probability=int(h.precip_probability),
            precipitation=u.precipitation(h.precip_mm, units),
            wind_speed=u.speed(h.wind_kph, units),
            wind_direction=int(h.wind_deg),
            uv_index=h.uv_index,
        )
        for h in ctx.snapshot.hours[ctx.index : ctx.index + hours]
    ]
    return HourlyResponse(**ctx.envelope(), hours=len(entries), hourly=entries)


def _day_out(day: DaySummary, units: Units) -> DayOut:
    """Convert a daily summary to its response model.

    Args:
        day: The daily summary.
        units: Requested unit system.

    Returns:
        The response model.
    """
    return DayOut(
        date=day.date,
        high=u.temperature(day.high_c, units),
        low=u.temperature(day.low_c, units),
        condition=day.condition,
        precipitation_probability=day.precip_probability,
        precipitation=u.precipitation(day.precip_mm, units),
        precipitation_type=day.precip_type,
        humidity=day.humidity_avg,
        wind_speed_max=u.speed(day.wind_max_kph, units),
        wind_gust_max=u.speed(day.gust_max_kph, units),
        uv_index_max=day.uv_max,
    )


def _daily(ctx: Context, days: int) -> DailyResponse:
    """Build a daily forecast response.

    Args:
        ctx: Request context.
        days: Number of days, starting with the ``as_of`` date.

    Returns:
        The daily forecast.
    """
    daily = [_day_out(day, ctx.units) for day in ctx.snapshot.days()[:days]]
    return DailyResponse(**ctx.envelope(), days=len(daily), daily=daily)


@router.get("/3day", response_model=DailyResponse)
def three_day_forecast(ctx: Context) -> DailyResponse:
    """Get the daily forecast for 3 days, starting today (or ``as_of``).

    Args:
        ctx: Request context with location, forecast and units.

    Returns:
        Three daily entries.
    """
    return _daily(ctx, 3)


@router.get("/7day", response_model=DailyResponse)
def seven_day_forecast(ctx: Context) -> DailyResponse:
    """Get the daily forecast for 7 days, starting today (or ``as_of``).

    Args:
        ctx: Request context with location, forecast and units.

    Returns:
        Seven daily entries.
    """
    return _daily(ctx, 7)
