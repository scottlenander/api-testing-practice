"""Current conditions."""

from fastapi import APIRouter

from weather_api import units as u
from weather_api.deps import Context, cardinal
from weather_api.models import CurrentConditions, CurrentResponse

router = APIRouter(tags=["weather"])


@router.get("/weather/current", response_model=CurrentResponse)
def current_weather(ctx: Context) -> CurrentResponse:
    """Get the conditions for the current local hour.

    Args:
        ctx: Request context with location, forecast and units.

    Returns:
        The current conditions.
    """
    h = ctx.snapshot.hours[ctx.index]
    units = ctx.units
    return CurrentResponse(
        **ctx.envelope(),
        current=CurrentConditions(
            time=h.time,
            temperature=u.temperature(h.temp_c, units),
            feels_like=u.temperature(h.feels_like_c, units),
            condition=h.condition,
            humidity=int(h.humidity),
            dew_point=u.temperature(h.dew_point_c, units),
            pressure=u.pressure(h.pressure_hpa, units),
            visibility=u.distance(h.visibility_km, units),
            uv_index=h.uv_index,
            cloud_cover=round(h.cloud * 100),
            wind_speed=u.speed(h.wind_kph, units),
            wind_gust=u.speed(h.gust_kph, units),
            wind_direction=int(h.wind_deg),
            wind_direction_cardinal=cardinal(h.wind_deg),
            precipitation_probability=int(h.precip_probability),
            is_day=h.is_day,
        ),
    )
