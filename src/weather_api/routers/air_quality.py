"""Air quality."""

from fastapi import APIRouter

from weather_api.deps import Context, forecast_meta, location_out
from weather_api.generator import aqi_category
from weather_api.models import AirQualityCurrent, AirQualityDay, AirQualityResponse, Pollutants

router = APIRouter(tags=["air quality"])


@router.get("/air-quality", response_model=AirQualityResponse)
def air_quality(ctx: Context) -> AirQualityResponse:
    """Get the current US EPA air quality index, pollutants and a 3-day outlook.

    The AQI is the highest of the PM2.5, PM10, O3 and NO2 sub-indexes; ``main_pollutant``
    names the one that sets it. The ``units`` parameter has no effect here.

    Args:
        ctx: Request context with location and forecast.

    Returns:
        Current air quality and the worst AQI for each of the next 3 days.
    """
    h = ctx.snapshot.hours[ctx.index]
    daily = [
        AirQualityDay(date=d.date, aqi_max=d.aqi_max, category=aqi_category(d.aqi_max))
        for d in ctx.snapshot.days()[:3]
    ]
    return AirQualityResponse(
        location=location_out(ctx.location),
        forecast=forecast_meta(ctx.snapshot),
        current=AirQualityCurrent(
            time=h.time,
            aqi=h.aqi,
            category=h.aqi_category,
            main_pollutant=h.main_pollutant,
            pollutants=Pollutants(pm2_5=h.pm25, pm10=h.pm10, o3=h.o3, no2=h.no2, so2=h.so2,
                                  co=h.co),
        ),
        daily=daily,
    )
