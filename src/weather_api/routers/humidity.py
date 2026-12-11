"""Humidity."""

from fastapi import APIRouter

from weather_api import units as u
from weather_api.deps import Context
from weather_api.models import HumidityCurrent, HumidityResponse, HumidityToday

router = APIRouter(tags=["humidity"])

_COMFORT = [(10, "Dry"), (16, "Comfortable"), (18, "Slightly humid"), (21, "Humid"),
            (24, "Very humid")]


def comfort_level(dew_point_c: float) -> str:
    """Describe how humid the air feels, based on the dew point.

    Args:
        dew_point_c: Dew point in °C.

    Returns:
        A comfort label, from ``"Dry"`` to ``"Oppressive"``.
    """
    for upper, label in _COMFORT:
        if dew_point_c < upper:
            return label
    return "Oppressive"


@router.get("/humidity", response_model=HumidityResponse)
def humidity(ctx: Context) -> HumidityResponse:
    """Get the current humidity and today's range.

    Comfort levels by dew point (°C): below 10 Dry, below 16 Comfortable,
    below 18 Slightly humid, below 21 Humid, below 24 Very humid, otherwise Oppressive.

    Args:
        ctx: Request context with location, forecast and units.

    Returns:
        Current humidity and today's minimum, maximum and average.
    """
    h = ctx.snapshot.hours[ctx.index]
    today = [r.humidity for r in ctx.snapshot.hours if r.time.date() == h.time.date()]
    return HumidityResponse(
        **ctx.envelope(),
        current=HumidityCurrent(
            time=h.time,
            relative_humidity=int(h.humidity),
            dew_point=u.temperature(h.dew_point_c, ctx.units),
            comfort_level=comfort_level(h.dew_point_c),
        ),
        today=HumidityToday(
            min=int(min(today)), max=int(max(today)), average=round(sum(today) / len(today))
        ),
    )
