"""Generate plausible fake weather for a real location.

A forecast covers 8 local days of hourly records, starting at local midnight on its issue date.
Only the first 7 days are exposed; the eighth absorbs daylight-saving shifts.
Each record holds a few "raw" values: temperature, humidity, cloud cover, precipitation,
wind, pressure and pollutants. Everything else is derived from them: dew point,
feels-like, condition, visibility, UV and AQI. A revised forecast can therefore nudge
the raw values and recompute the rest, so every field stays consistent.

Randomness comes from a per-forecast seeded :class:`faker.Faker` instance.
"""

import math
import secrets
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from random import Random
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import elevation
from faker import Faker

from weather_api.locations import Location

FORECAST_DAYS = 7
GENERATED_DAYS = FORECAST_DAYS + 1

# Countries whose cities get a higher particulate baseline, for more varied AQI values.
_POLLUTED = {"IN": 5.0, "PK": 5.0, "BD": 5.0, "CN": 3.0, "NG": 3.5, "EG": 3.0, "ID": 2.5,
             "VN": 2.5, "TH": 2.0, "MX": 1.8, "TR": 1.8, "IR": 2.5, "SA": 2.5, "AE": 2.2}

_PM25 = [(0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
         (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500)]
_PM10 = [(0, 54, 0, 50), (55, 154, 51, 100), (155, 254, 101, 150), (255, 354, 151, 200),
         (355, 424, 201, 300), (425, 604, 301, 500)]
_O3 = [(0, 54, 0, 50), (55, 70, 51, 100), (71, 85, 101, 150), (86, 105, 151, 200),
       (106, 200, 201, 300)]
_NO2 = [(0, 53, 0, 50), (54, 100, 51, 100), (101, 360, 101, 150), (361, 649, 151, 200),
        (650, 1249, 201, 300), (1250, 2049, 301, 500)]
_AQI_CATEGORIES = [(50, "Good"), (100, "Moderate"), (150, "Unhealthy for Sensitive Groups"),
                   (200, "Unhealthy"), (300, "Very Unhealthy"), (10_000, "Hazardous")]

PRECIP_CONDITIONS = ("Thunderstorm", "Snow", "Sleet", "Rain", "Light Snow", "Light Rain")


@dataclass(slots=True)
class HourRecord:
    """One hour of weather, in metric units.

    Raw attributes (set by the generator and nudged by revisions):

    Attributes:
        time: Start of the hour, in the location's local time zone.
        temp_c: Air temperature in °C.
        humidity: Relative humidity in percent.
        cloud: Cloud cover as a fraction, 0–1.
        precip_probability: Chance of precipitation in percent.
        precip_mm: Expected precipitation in mm.
        storm: Whether convective storms are expected.
        wind_kph: Mean wind speed in km/h.
        gust_factor: Gust speed divided by mean wind speed.
        wind_deg: Direction the wind blows from, in degrees.
        pressure_hpa: Sea-level pressure in hPa.
        pm25: PM2.5 concentration in µg/m³.
        pm10: PM10 concentration in µg/m³.
        o3: Ozone in ppb.
        no2: Nitrogen dioxide in ppb.
        so2: Sulphur dioxide in ppb.
        co: Carbon monoxide in ppm.

    Derived attributes (set by :func:`derive`):

    Attributes:
        dew_point_c: Dew point in °C.
        feels_like_c: Apparent temperature in °C.
        gust_kph: Gust speed in km/h.
        precip_type: ``"none"``, ``"rain"``, ``"sleet"`` or ``"snow"``.
        visibility_km: Visibility in km.
        condition: Short description, for example ``"Partly Cloudy"``.
        is_day: Whether the sun is above the horizon.
        uv_index: UV index.
        aqi: US EPA air quality index.
        aqi_category: EPA category name for ``aqi``.
        main_pollutant: Pollutant that sets the AQI.
    """

    time: datetime
    temp_c: float
    humidity: float
    cloud: float
    precip_probability: float
    precip_mm: float
    storm: bool
    wind_kph: float
    gust_factor: float
    wind_deg: float
    pressure_hpa: float
    pm25: float
    pm10: float
    o3: float
    no2: float
    so2: float
    co: float
    dew_point_c: float = 0.0
    feels_like_c: float = 0.0
    gust_kph: float = 0.0
    precip_type: str = "none"
    visibility_km: float = 10.0
    condition: str = "Clear"
    is_day: bool = False
    uv_index: float = 0.0
    aqi: int = 0
    aqi_category: str = "Good"
    main_pollutant: str = "pm2_5"


@dataclass(slots=True)
class DaySummary:
    """Weather summary for one local calendar day, in metric units.

    Attributes:
        date: The local date.
        high_c: Highest hourly temperature.
        low_c: Lowest hourly temperature.
        condition: Dominant daytime condition.
        precip_probability: Highest hourly chance of precipitation, in percent.
        precip_mm: Total expected precipitation.
        precip_type: Main precipitation type.
        humidity_avg: Mean relative humidity.
        wind_max_kph: Highest mean wind speed.
        gust_max_kph: Highest gust.
        uv_max: Highest UV index.
        aqi_max: Highest AQI.
    """

    date: date
    high_c: float
    low_c: float
    condition: str
    precip_probability: int
    precip_mm: float
    precip_type: str
    humidity_avg: int
    wind_max_kph: float
    gust_max_kph: float
    uv_max: float
    aqi_max: int


@dataclass(slots=True)
class ForecastSnapshot:
    """A stored forecast for one location and issue date.

    Attributes:
        forecast_id: Unique id for this version of the forecast.
        location: The location the forecast is for.
        issue_date: Local date the forecast is "as of".
        issued_at: When the forecast was generated (UTC).
        revision: 1 for a first forecast; higher numbers for regenerated ones.
        revised_from: Id of the forecast this one was derived from, if any.
        hours: Hourly records starting at local midnight on ``issue_date``.
    """

    forecast_id: str
    location: Location
    issue_date: date
    issued_at: datetime
    revision: int
    revised_from: str | None
    hours: list[HourRecord] = field(repr=False)

    def index_at(self, moment: datetime) -> int:
        """Find the hourly record that contains a moment.

        Args:
            moment: A timezone-aware datetime.

        Returns:
            Index of the matching record, clamped to the generated range.
        """
        delta = moment.astimezone(UTC) - self.hours[0].time.astimezone(UTC)
        index = int(delta.total_seconds() // 3600)
        return max(0, min(index, len(self.hours) - 1))

    def days(self) -> list[DaySummary]:
        """Summarise the hourly records into daily values.

        Returns:
            One summary for each of the 7 forecast days, starting on the issue date.
        """
        by_date: dict[date, list[HourRecord]] = {}
        for record in self.hours:
            by_date.setdefault(record.time.date(), []).append(record)
        dates = sorted(by_date)[:FORECAST_DAYS]
        return [summarise_day(d, by_date[d]) for d in dates]


def summarise_day(day: date, records: list[HourRecord]) -> DaySummary:
    """Build a daily summary from one day's hourly records.

    Args:
        day: The local date.
        records: That day's hourly records.

    Returns:
        The summary.
    """
    daytime = [r for r in records if r.is_day] or records
    wet = Counter(r.condition for r in daytime if r.condition in PRECIP_CONDITIONS)
    if wet and sum(wet.values()) >= 3:
        condition = wet.most_common(1)[0][0]
    else:
        condition = Counter(r.condition for r in daytime).most_common(1)[0][0]
    amounts = Counter[str]()
    for r in records:
        if r.precip_mm > 0:
            amounts[r.precip_type] += r.precip_mm
    return DaySummary(
        date=day,
        high_c=max(r.temp_c for r in records),
        low_c=min(r.temp_c for r in records),
        condition=condition,
        precip_probability=int(max(r.precip_probability for r in records)),
        precip_mm=round(sum(r.precip_mm for r in records), 2),
        precip_type=amounts.most_common(1)[0][0] if amounts else "none",
        humidity_avg=round(sum(r.humidity for r in records) / len(records)),
        wind_max_kph=max(r.wind_kph for r in records),
        gust_max_kph=max(r.gust_kph for r in records),
        uv_max=max(r.uv_index for r in records),
        aqi_max=max(r.aqi for r in records),
    )


def _clamp(value: float, low: float, high: float) -> float:
    """Limit a value to a range.

    Args:
        value: The value.
        low: Lower bound.
        high: Upper bound.

    Returns:
        ``value`` limited to ``[low, high]``.
    """
    return max(low, min(high, value))


def _sub_index(value: float, table: list[tuple[float, float, int, int]]) -> int:
    """Convert a pollutant concentration to an AQI value using EPA breakpoints.

    Args:
        value: Truncated concentration.
        table: ``(conc_low, conc_high, aqi_low, aqi_high)`` breakpoints.

    Returns:
        The AQI value for this pollutant, at most 500.
    """
    for c_lo, c_hi, i_lo, i_hi in table:
        if value <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (max(value, c_lo) - c_lo) + i_lo)
    return 500


def aqi_category(aqi: int) -> str:
    """Name the EPA category for an AQI value.

    Args:
        aqi: AQI value.

    Returns:
        The category name, for example ``"Moderate"``.
    """
    for upper, name in _AQI_CATEGORIES:
        if aqi <= upper:
            return name
    return "Hazardous"


def _feels_like(temp_c: float, humidity: float, wind_kph: float) -> float:
    """Calculate the apparent temperature using wind chill or the heat index.

    Args:
        temp_c: Air temperature in °C.
        humidity: Relative humidity in percent.
        wind_kph: Wind speed in km/h.

    Returns:
        Apparent temperature in °C.
    """
    if temp_c <= 10 and wind_kph > 4.8:
        v = wind_kph**0.16
        return 13.12 + 0.6215 * temp_c - 11.37 * v + 0.3965 * temp_c * v
    if temp_c >= 27 and humidity >= 40:
        t = temp_c * 9 / 5 + 32
        rh = humidity
        hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh
              - 6.83783e-3 * t * t - 5.481717e-2 * rh * rh + 1.22874e-3 * t * t * rh
              + 8.5282e-4 * t * rh * rh - 1.99e-6 * t * t * rh * rh)
        return (hi - 32) * 5 / 9
    return temp_c


def derive(record: HourRecord, observer: Observer) -> None:
    """Round the raw values and fill in every derived field of a record.

    Args:
        record: The record to update in place.
        observer: Observer at the location, used for sun elevation.
    """
    r = record
    r.temp_c = round(r.temp_c, 1)
    r.humidity = round(_clamp(r.humidity, 5, 100))
    r.cloud = _clamp(r.cloud, 0, 1)
    r.precip_probability = round(_clamp(r.precip_probability, 0, 100))
    if r.precip_probability < 30:
        r.precip_mm = 0.0
    r.precip_mm = round(max(0.0, r.precip_mm), 1)
    if r.precip_mm > 0:
        r.humidity = max(r.humidity, 85)
    r.wind_kph = round(max(0.0, r.wind_kph), 1)
    r.gust_kph = round(r.wind_kph * r.gust_factor, 1)
    r.wind_deg = round(r.wind_deg % 360)
    r.pressure_hpa = round(r.pressure_hpa, 1)

    a, b = 17.62, 243.12
    gamma = math.log(r.humidity / 100) + a * r.temp_c / (b + r.temp_c)
    r.dew_point_c = round(b * gamma / (a - gamma), 1)
    r.feels_like_c = round(_feels_like(r.temp_c, r.humidity, r.wind_kph), 1)

    if r.precip_mm <= 0 and r.precip_probability < 10:
        r.precip_type = "none"
    elif r.temp_c <= 0:
        r.precip_type = "snow"
    elif r.temp_c < 2.5:
        r.precip_type = "sleet"
    else:
        r.precip_type = "rain"

    foggy = r.humidity >= 97 and r.wind_kph < 10 and r.precip_mm == 0
    if foggy:
        r.visibility_km = round(0.2 + (100 - r.humidity) * 0.25, 1)
    elif r.precip_mm > 0 and r.precip_type == "snow":
        r.visibility_km = round(max(0.5, 10 - r.precip_mm * 8), 1)
    elif r.precip_mm > 0:
        r.visibility_km = round(max(1.5, 10 - r.precip_mm * 2.5), 1)
    else:
        r.visibility_km = round(10 + 10 * (1 - r.humidity / 100), 1)

    if r.precip_mm > 0:
        if r.precip_type == "snow":
            r.condition = "Snow" if r.precip_mm >= 0.5 else "Light Snow"
        elif r.precip_type == "sleet":
            r.condition = "Sleet"
        elif r.storm:
            r.condition = "Thunderstorm"
        else:
            r.condition = "Rain" if r.precip_mm >= 1 else "Light Rain"
    elif foggy:
        r.condition = "Fog"
    elif r.cloud < 0.2:
        r.condition = "Clear"
    elif r.cloud < 0.5:
        r.condition = "Partly Cloudy"
    elif r.cloud < 0.85:
        r.condition = "Mostly Cloudy"
    else:
        r.condition = "Overcast"

    sun = elevation(observer, r.time)
    r.is_day = sun > -0.833
    clear_sky_uv = 12.5 * math.sin(math.radians(sun)) ** 1.4 if sun > 0 else 0.0
    r.uv_index = round(clear_sky_uv * (1 - 0.7 * r.cloud), 1)

    r.pm25 = math.floor(max(0.0, r.pm25) * 10) / 10
    r.pm10 = float(math.floor(max(r.pm25, r.pm10)))
    r.o3 = float(math.floor(max(0.0, r.o3)))
    r.no2 = float(math.floor(max(0.0, r.no2)))
    r.so2 = round(max(0.0, r.so2), 1)
    r.co = round(max(0.0, r.co), 2)
    indexes = {
        "pm2_5": _sub_index(r.pm25, _PM25),
        "pm10": _sub_index(r.pm10, _PM10),
        "o3": _sub_index(r.o3, _O3),
        "no2": _sub_index(r.no2, _NO2),
    }
    r.main_pollutant, r.aqi = max(indexes.items(), key=lambda kv: kv[1])
    r.aqi_category = aqi_category(r.aqi)


def _local_hours(location: Location, issue_date: date, count: int) -> list[datetime]:
    """List the start of each hour from local midnight on a date.

    Args:
        location: The location, which sets the time zone.
        issue_date: First local date.
        count: Number of hours.

    Returns:
        Timezone-aware local datetimes, one hour apart in real (UTC) time.
    """
    tz = ZoneInfo(location.timezone)
    start = datetime.combine(issue_date, time(0), tz).astimezone(UTC)
    return [(start + timedelta(hours=i)).astimezone(tz) for i in range(count)]


def _fresh_hours(location: Location, issue_date: date, rng: Random) -> list[HourRecord]:
    """Generate brand-new raw hourly values from a simple climate model.

    Args:
        location: The location.
        issue_date: First local date.
        rng: Random source.

    Returns:
        Hourly records, raw fields only.
    """
    lat = abs(location.latitude)
    annual_mean = 27 - 0.45 * max(0.0, lat - 15)
    seasonal_amp = min(16.0, 0.28 * max(0.0, lat - 10))
    hemisphere = 1 if location.latitude >= 0 else -1
    pollution = _POLLUTED.get(location.country_code, 1.0)

    days = GENERATED_DAYS + 1
    anomaly, cloud, wet, wind, wind_dir, pressure, rh, pm = [], [], [], [], [], [], [], []
    a = rng.gauss(0, 2.5)
    c = rng.random()
    p = rng.gauss(1013, 6)
    d = rng.uniform(0, 360)
    for _ in range(days):
        a = 0.6 * a + rng.gauss(0, 2.5)
        c = _clamp(0.5 * c + 0.5 * rng.random() + rng.gauss(0, 0.1), 0, 1)
        p = 0.7 * p + 0.3 * 1013 + rng.gauss(0, 5)
        d = d + rng.gauss(0, 45)
        anomaly.append(a)
        cloud.append(c)
        wet.append(rng.lognormvariate(0, 0.6))
        wind.append(rng.lognormvariate(math.log(12), 0.45))
        wind_dir.append(d)
        pressure.append(p)
        rh.append(rng.uniform(45, 85))
        pm.append(rng.lognormvariate(math.log(7 * pollution), 0.5))

    records = []
    for i, moment in enumerate(_local_hours(location, issue_date, GENERATED_DAYS * 24)):
        day_pos = i / 24
        k = min(int(day_pos), days - 2)
        frac = day_pos - k

        def lerp(series: list[float]) -> float:
            return series[k] * (1 - frac) + series[k + 1] * frac

        doy = moment.timetuple().tm_yday
        season = hemisphere * math.cos(2 * math.pi * (doy - 200) / 365.25)
        hour = moment.hour + moment.minute / 60
        shape = math.cos(2 * math.pi * (hour - 15) / 24)
        cl = _clamp(lerp(cloud) + rng.gauss(0, 0.06), 0, 1)
        temp = (annual_mean + seasonal_amp * season + lerp(anomaly)
                + (2 + 3 * (1 - cl)) * shape + rng.gauss(0, 0.3))
        pop = 160 * (cl - 0.55) + 20 * (lerp(wet) - 1) + rng.gauss(0, 6)
        amount = rng.uniform(0.1, 1.2) * lerp(wet) * _clamp(pop, 0, 100) / 100 * 2.5
        speed = lerp(wind) * (1 + 0.25 * shape) + rng.gauss(0, 1.2)
        pm25 = lerp(pm) * (1 + 0.3 * math.cos(2 * math.pi * (hour - 8) / 24))
        records.append(
            HourRecord(
                time=moment,
                temp_c=temp,
                humidity=lerp(rh) - 12 * shape + 20 * (cl - 0.5) + rng.gauss(0, 2),
                cloud=cl,
                precip_probability=pop,
                precip_mm=amount,
                storm=temp > 18 and pop > 70 and rng.random() < 0.35,
                wind_kph=speed,
                gust_factor=rng.uniform(1.25, 1.7),
                wind_deg=lerp(wind_dir) + rng.gauss(0, 10),
                pressure_hpa=lerp(pressure) - 6 * (cl - 0.5) + rng.gauss(0, 0.4),
                pm25=pm25,
                pm10=pm25 * rng.uniform(1.3, 2.2),
                o3=20 + 35 * max(0.0, shape) * (1 - cl) + rng.gauss(0, 3),
                no2=8 * pollution * (1.2 - 0.4 * shape) + rng.gauss(0, 2),
                so2=rng.uniform(0.5, 3) * pollution,
                co=rng.uniform(0.2, 0.6) * pollution,
            )
        )
    return records


def _revise(previous: ForecastSnapshot, records: list[HourRecord], issue_date: date,
            rng: Random) -> None:
    """Base overlapping hours on an earlier forecast, with drift that grows with lead time.

    Args:
        previous: The earlier forecast.
        records: The new forecast's fresh records, updated in place.
        issue_date: The new forecast's issue date.
        rng: Random source.
    """
    old = {r.time.astimezone(UTC): r for r in previous.hours}
    shifts: dict[date, tuple[float, ...]] = {}
    for r in records:
        prior = old.get(r.time.astimezone(UTC))
        if prior is None:
            continue
        lead = max(0, (r.time.date() - issue_date).days)
        if r.time.date() not in shifts:
            s = 0.4 + 0.35 * lead
            shifts[r.time.date()] = (rng.gauss(0, 1.2 * s), rng.gauss(0, 0.08 * s),
                                     rng.gauss(0, 8 * s), rng.gauss(0, 0.12 * s),
                                     rng.gauss(0, 1.5 * s), rng.gauss(0, 4 * s),
                                     rng.gauss(0, 0.2 * s), rng.gauss(0, 15 * s))
        dt, dc, dp, dw, dpr, dh, dpm, dd = shifts[r.time.date()]
        r.temp_c = prior.temp_c + dt
        r.cloud = _clamp(prior.cloud + dc, 0, 1)
        r.precip_probability = prior.precip_probability + dp
        ratio = r.precip_probability / prior.precip_probability if prior.precip_probability else 1
        r.precip_mm = prior.precip_mm * max(0.0, ratio) * math.exp(rng.gauss(0, 0.1))
        if prior.precip_mm == 0 and r.precip_probability >= 30:
            r.precip_mm = rng.uniform(0.05, 0.4)
        r.storm = prior.storm
        r.wind_kph = prior.wind_kph * math.exp(dw)
        r.gust_factor = prior.gust_factor
        r.wind_deg = prior.wind_deg + dd
        r.pressure_hpa = prior.pressure_hpa + dpr
        r.humidity = prior.humidity + dh
        r.pm25 = prior.pm25 * math.exp(dpm)
        r.pm10 = prior.pm10 * math.exp(dpm)
        r.o3, r.no2, r.so2, r.co = prior.o3, prior.no2, prior.so2, prior.co


def generate(location: Location, issue_date: date,
             previous: ForecastSnapshot | None = None) -> ForecastSnapshot:
    """Generate a forecast, optionally as a revision of an earlier one.

    Args:
        location: The location.
        issue_date: Local date the forecast is "as of".
        previous: An earlier forecast for the same location. If given, hours that overlap
            it start from its values plus random drift.

    Returns:
        The new forecast.
    """
    fake = Faker()
    fake.seed_instance(secrets.randbits(64))
    rng = fake.random
    records = _fresh_hours(location, issue_date, rng)
    if previous is not None:
        _revise(previous, records, issue_date, rng)
    observer = Observer(latitude=location.latitude, longitude=location.longitude)
    for record in records:
        derive(record, observer)
    same_date = previous is not None and previous.issue_date == issue_date
    return ForecastSnapshot(
        forecast_id=str(uuid.UUID(fake.uuid4())),
        location=location,
        issue_date=issue_date,
        issued_at=datetime.now(UTC).replace(microsecond=0),
        revision=previous.revision + 1 if same_date and previous else 1,
        revised_from=previous.forecast_id if previous else None,
        hours=records,
    )
