"""Shared request dependencies: location resolution, units, ``as_of`` and the forecast."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, Query

from weather_api.config import settings
from weather_api.errors import ApiError, validation_error
from weather_api.generator import ForecastSnapshot
from weather_api.locations import Location, get_index
from weather_api.models import ForecastMeta, LocationOut, UnitsOut
from weather_api.store import store
from weather_api.units import UNIT_LABELS, Units

_CARDINALS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def cardinal(degrees: float) -> str:
    """Convert a bearing to a 16-point compass direction.

    Args:
        degrees: Bearing in degrees.

    Returns:
        A compass point such as ``"NNE"``.
    """
    return _CARDINALS[round(degrees / 22.5) % 16]


def resolve_location(
    location: Annotated[
        str | None,
        Query(
            description='Place name ("Paris, France", "New York, NY", "Tokyo") or a GeoNames '
            "id. Takes precedence over lat/lon.",
            min_length=1,
            max_length=200,
        ),
    ] = None,
    lat: Annotated[float | None, Query(ge=-90, le=90, description="Latitude.")] = None,
    lon: Annotated[float | None, Query(ge=-180, le=180, description="Longitude.")] = None,
) -> Location:
    """Resolve the requested location.

    Args:
        location: Free-text place name or GeoNames id.
        lat: Latitude, used together with ``lon`` when ``location`` is not given.
        lon: Longitude, used together with ``lat`` when ``location`` is not given.

    Returns:
        The resolved location.

    Raises:
        ApiError: 422 if no usable location was given; 404 if nothing matched.
    """
    index = get_index()
    if location is not None:
        found = index.resolve(location)
        if found is None:
            raise ApiError(404, "location_not_found", f"No location matches '{location}'.")
        return found
    if lat is None and lon is None:
        raise validation_error("Provide 'location', or both 'lat' and 'lon'.", "location")
    if lat is None or lon is None:
        raise validation_error("'lat' and 'lon' must be given together.", "lat" if lat is None else "lon")
    found = index.nearest(lat, lon)
    if found is None:
        raise ApiError(404, "location_not_found", f"No known place near ({lat}, {lon}).")
    return found


def local_today(location: Location) -> date:
    """Return today's date in a location's time zone.

    Args:
        location: The location.

    Returns:
        The local date.
    """
    return datetime.now(ZoneInfo(location.timezone)).date()


def check_date_range(value: date, location: Location, field: str) -> None:
    """Check that a date is within the allowed window around today.

    Args:
        value: The requested date.
        location: The location whose local "today" is used.
        field: Query parameter name, for error messages.

    Raises:
        ApiError: 422 if the date is more than the allowed number of days away.
    """
    today = local_today(location)
    limit = timedelta(days=settings.max_as_of_days)
    if not today - limit <= value <= today + limit:
        raise validation_error(
            f"'{field}' must be within {settings.max_as_of_days} days of today ({today}).", field
        )


def check_hours(hours: int, maximum: int, field: str = "hours") -> None:
    """Check an hour-window size.

    Args:
        hours: Requested number of hours.
        maximum: Largest allowed value.
        field: Query parameter name, for error messages.

    Raises:
        ApiError: 422 if ``hours`` is not between 1 and ``maximum``.
    """
    if not 1 <= hours <= maximum:
        raise validation_error(f"'{field}' must be between 1 and {maximum}.", field)


@dataclass(frozen=True, slots=True)
class WeatherContext:
    """Everything a weather endpoint needs.

    Attributes:
        location: The resolved location.
        snapshot: The stored forecast for the location and ``as_of`` date.
        now: The simulated current local time.
        index: Index of the current hour within ``snapshot.hours``.
        units: Requested unit system.
    """

    location: Location
    snapshot: ForecastSnapshot
    now: datetime
    index: int
    units: Units

    def envelope(self) -> dict[str, object]:
        """Build the location, forecast and units fields every weather response shares.

        Returns:
            The shared fields.
        """
        return {
            "location": location_out(self.location),
            "forecast": forecast_meta(self.snapshot),
            "units": UnitsOut(**UNIT_LABELS[self.units]),
        }


def location_out(location: Location) -> LocationOut:
    """Convert a location to its response model.

    Args:
        location: The location.

    Returns:
        The response model.
    """
    return LocationOut(**location.to_dict())


def forecast_meta(snapshot: ForecastSnapshot) -> ForecastMeta:
    """Describe a stored forecast.

    Args:
        snapshot: The forecast.

    Returns:
        Its metadata.
    """
    return ForecastMeta(
        forecast_id=snapshot.forecast_id,
        as_of=snapshot.issue_date,
        issued_at=snapshot.issued_at,
        revision=snapshot.revision,
        revised_from=snapshot.revised_from,
    )


def simulated_now(location: Location, as_of: date) -> datetime:
    """Return the current local time, moved onto the ``as_of`` date.

    Args:
        location: The location.
        as_of: The simulated date.

    Returns:
        A timezone-aware datetime on ``as_of`` with the current local time of day.
    """
    real = datetime.now(ZoneInfo(location.timezone))
    if real.date() == as_of:
        return real
    return datetime.combine(as_of, real.time().replace(tzinfo=None), real.tzinfo)


def weather_context(
    location: Annotated[Location, Depends(resolve_location)],
    units: Annotated[Units, Query(description="Unit system for the values.")] = Units.METRIC,
    as_of: Annotated[
        date | None,
        Query(
            description="Simulated local date (YYYY-MM-DD). Defaults to today at the location. "
            "Must be within 30 days of today."
        ),
    ] = None,
) -> WeatherContext:
    """Resolve the location and load (or create) its stored forecast.

    Args:
        location: The resolved location.
        units: Requested unit system.
        as_of: Simulated local date; defaults to today.

    Returns:
        The context for the request.
    """
    issue_date = as_of or local_today(location)
    check_date_range(issue_date, location, "as_of")
    snapshot = store.get_or_create(location, issue_date)
    now = simulated_now(location, issue_date)
    return WeatherContext(location, snapshot, now, snapshot.index_at(now), units)


Context = Annotated[WeatherContext, Depends(weather_context)]
