"""Pydantic response models. They define the documented contract shown in ``/docs``."""

from datetime import date as Date
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PrecipType = Literal["none", "rain", "sleet", "snow"]


class LocationOut(BaseModel):
    """A resolved real-world place."""

    id: str = Field(description="GeoNames id. Can be passed back as `location`.")
    name: str = Field(description='Display name, e.g. "New York City, NY" or "Paris, France".')
    city: str
    region: str | None = Field(description="US state code for US cities, otherwise null.")
    country: str
    country_code: str = Field(description="ISO 3166-1 alpha-2 code.")
    latitude: float
    longitude: float
    timezone: str = Field(description="IANA time zone; all local times use it.")
    population: int


class ForecastMeta(BaseModel):
    """Identifies the stored forecast a response was read from."""

    forecast_id: str = Field(description="Changes whenever the forecast is regenerated.")
    as_of: Date = Field(description="Local issue date of the forecast.")
    issued_at: datetime = Field(description="When the forecast was generated (UTC).")
    revision: int = Field(description="1 for a first forecast; increases on regeneration.")
    revised_from: str | None = Field(description="forecast_id this forecast was derived from.")


class UnitsOut(BaseModel):
    """Unit labels for the values in a response."""

    temperature: str
    speed: str
    precipitation: str
    distance: str
    pressure: str


class WeatherEnvelope(BaseModel):
    """Fields shared by every weather response."""

    location: LocationOut
    forecast: ForecastMeta
    units: UnitsOut


class CurrentConditions(BaseModel):
    """Conditions for the current local hour."""

    time: datetime = Field(description="Start of the current hour, local time.")
    temperature: float
    feels_like: float
    condition: str
    humidity: int = Field(description="Relative humidity, percent.")
    dew_point: float
    pressure: float
    visibility: float
    uv_index: float
    cloud_cover: int = Field(description="Percent.")
    wind_speed: float
    wind_gust: float
    wind_direction: int = Field(description="Degrees the wind blows from (0–359).")
    wind_direction_cardinal: str
    precipitation_probability: int = Field(description="Percent.")
    is_day: bool


class CurrentResponse(WeatherEnvelope):
    """Response for ``/v1/weather/current``."""

    current: CurrentConditions


class HourOut(BaseModel):
    """One hour of the hourly forecast."""

    time: datetime
    temperature: float
    feels_like: float
    condition: str
    humidity: int
    precipitation_probability: int
    precipitation: float
    wind_speed: float
    wind_direction: int
    uv_index: float


class HourlyResponse(WeatherEnvelope):
    """Response for ``/v1/forecast/hourly``."""

    hours: int = Field(description="Number of entries in `hourly`.")
    hourly: list[HourOut]


class DayOut(BaseModel):
    """One day of the daily forecast."""

    date: Date
    high: float
    low: float
    condition: str
    precipitation_probability: int
    precipitation: float
    precipitation_type: PrecipType
    humidity: int = Field(description="Average relative humidity, percent.")
    wind_speed_max: float
    wind_gust_max: float
    uv_index_max: float


class DailyResponse(WeatherEnvelope):
    """Response for ``/v1/forecast/3day`` and ``/v1/forecast/7day``."""

    days: int
    daily: list[DayOut]


class PrecipHour(BaseModel):
    """Precipitation for one hour."""

    time: datetime
    probability: int
    amount: float
    type: PrecipType


class PrecipSummary(BaseModel):
    """Precipitation over the whole window."""

    probability_max: int
    total: float
    type: PrecipType = Field(description="Type contributing the most precipitation.")


class PrecipitationResponse(WeatherEnvelope):
    """Response for ``/v1/precipitation``."""

    window_hours: int
    summary: PrecipSummary
    hourly: list[PrecipHour]


class WindOut(BaseModel):
    """Wind at one time."""

    time: datetime
    speed: float
    gust: float
    direction: int
    direction_cardinal: str


class WindResponse(WeatherEnvelope):
    """Response for ``/v1/wind``."""

    current: WindOut
    hourly: list[WindOut]


class HumidityCurrent(BaseModel):
    """Humidity for the current hour."""

    time: datetime
    relative_humidity: int
    dew_point: float
    comfort_level: str


class HumidityToday(BaseModel):
    """Humidity range for the current local day."""

    min: int
    max: int
    average: int


class HumidityResponse(WeatherEnvelope):
    """Response for ``/v1/humidity``."""

    current: HumidityCurrent
    today: HumidityToday


class Pollutants(BaseModel):
    """Pollutant concentrations."""

    pm2_5: float = Field(description="µg/m³")
    pm10: float = Field(description="µg/m³")
    o3: float = Field(description="ppb")
    no2: float = Field(description="ppb")
    so2: float = Field(description="ppb")
    co: float = Field(description="ppm")


class AirQualityCurrent(BaseModel):
    """Air quality for the current hour."""

    time: datetime
    aqi: int = Field(description="US EPA AQI, 0–500.")
    category: str
    main_pollutant: str
    pollutants: Pollutants


class AirQualityDay(BaseModel):
    """Worst air quality of one day."""

    date: Date
    aqi_max: int
    category: str


class AirQualityResponse(BaseModel):
    """Response for ``/v1/air-quality``."""

    location: LocationOut
    forecast: ForecastMeta
    current: AirQualityCurrent
    daily: list[AirQualityDay]


class AstronomyResponse(BaseModel):
    """Response for ``/v1/astronomy``."""

    location: LocationOut
    date: Date = Field(description="Local date the times are for.")
    sunrise: datetime | None = Field(description="Local time; null during polar day/night.")
    sunset: datetime | None
    solar_noon: datetime
    day_length_seconds: int
    day_length: str = Field(description="HH:MM:SS")
    polar: Literal["polar_night", "midnight_sun"] | None


class SearchResponse(BaseModel):
    """Response for ``/v1/locations/search``."""

    query: str
    total: int
    limit: int
    offset: int
    next_offset: int | None = Field(description="Offset of the next page, or null on the last.")
    results: list[LocationOut]


class StoredForecast(BaseModel):
    """A forecast held in the store."""

    location: LocationOut
    forecast: ForecastMeta


class StoredForecastList(BaseModel):
    """Response for ``GET /v1/admin/forecasts``."""

    count: int
    forecasts: list[StoredForecast]


class DeleteResult(BaseModel):
    """Response for ``DELETE /v1/admin/forecasts``."""

    deleted: int


class Health(BaseModel):
    """Response for ``/health``."""

    status: str
    version: str
    stored_forecasts: int
    locations_loaded: int
