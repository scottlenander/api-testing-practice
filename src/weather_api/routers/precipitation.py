"""Precipitation."""

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Query

from weather_api import units as u
from weather_api.deps import Context, check_hours
from weather_api.models import PrecipHour, PrecipitationResponse, PrecipSummary

router = APIRouter(tags=["precipitation"])


@router.get("/precipitation", response_model=PrecipitationResponse)
def precipitation(
    ctx: Context,
    hours: Annotated[
        int, Query(description="Window size in hours, from the current hour (1–48).")
    ] = 24,
) -> PrecipitationResponse:
    """Get precipitation chances and amounts over a window of hours.

    Args:
        ctx: Request context with location, forecast and units.
        hours: Window size.

    Returns:
        Hourly precipitation and a summary of the window.
    """
    check_hours(hours, 48)
    window = ctx.snapshot.hours[ctx.index : ctx.index + hours]
    by_type = Counter[str]()
    for h in window:
        if h.precip_mm > 0:
            by_type[h.precip_type] += h.precip_mm
    summary = PrecipSummary(
        probability_max=int(max(h.precip_probability for h in window)),
        total=u.precipitation(sum(h.precip_mm for h in window), ctx.units),
        type=by_type.most_common(1)[0][0] if by_type else "none",
    )
    hourly = [
        PrecipHour(
            time=h.time,
            probability=int(h.precip_probability),
            amount=u.precipitation(h.precip_mm, ctx.units),
            type=h.precip_type,
        )
        for h in window
    ]
    return PrecipitationResponse(
        **ctx.envelope(), window_hours=len(window), summary=summary, hourly=hourly
    )
