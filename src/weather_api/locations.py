"""Resolve real-world place names and coordinates using the offline GeoNames data.

Accepted inputs:

* ``"City"``: the best-known city with that name, for example ``"Paris"`` or ``"Tokyo"``
* ``"City, ST"`` or ``"City, State"``: a US city, for example ``"New York, NY"``
* ``"City, Country"``: by country name, or ISO-2 or ISO-3 code, for example
  ``"Paris, France"`` or ``"Paris, FR"``
* ``"City, ST, Country"``: for example ``"Portland, OR, USA"``
* a GeoNames id, for example ``"5128581"``
* coordinates, resolved to the nearest known city

Several places can match. Exact matches on a city's main name rank first, then
larger populations.
"""

import bisect
import math
import re
import threading
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property

import geonamescache

from weather_api.config import settings

_NAME_OK = re.compile(r"^[a-z0-9 .'()]+$")

_COUNTRY_ALIASES = {
    "usa": "US",
    "us": "US",
    "united states of america": "US",
    "america": "US",
    "uk": "GB",
    "great britain": "GB",
    "britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "south korea": "KR",
    "korea": "KR",
    "north korea": "KP",
    "russia": "RU",
    "czech republic": "CZ",
    "uae": "AE",
}


def normalize(text: str) -> str:
    """Normalise a place name so lookups ignore case, accents and punctuation.

    Args:
        text: Raw place name.

    Returns:
        Lower-case ASCII text with hyphens turned into spaces and spaces collapsed.
    """
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    folded = folded.lower().replace("-", " ").replace(",", " ")
    return re.sub(r"\s+", " ", folded).strip()


@dataclass(frozen=True, slots=True)
class Location:
    """A resolved place.

    Attributes:
        id: GeoNames id, as a string.
        city: The city's main name.
        region: US state code for US cities, otherwise ``None``.
        country: Country name.
        country_code: ISO 3166-1 alpha-2 code.
        latitude: Latitude in decimal degrees.
        longitude: Longitude in decimal degrees.
        timezone: IANA time zone name.
        population: Population from GeoNames.
    """

    id: str
    city: str
    region: str | None
    country: str
    country_code: str
    latitude: float
    longitude: float
    timezone: str
    population: int

    @property
    def name(self) -> str:
        """Display name, such as ``"New York City, NY"`` or ``"Paris, France"``."""
        return f"{self.city}, {self.region or self.country}"

    def to_dict(self) -> dict[str, object]:
        """Serialise the location for a response.

        Returns:
            The public fields of the location.
        """
        return {
            "id": self.id,
            "name": self.name,
            "city": self.city,
            "region": self.region,
            "country": self.country,
            "country_code": self.country_code,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "timezone": self.timezone,
            "population": self.population,
        }


class LocationIndex:
    """In-memory index of GeoNames cities.

    Attributes:
        by_id: Locations keyed by GeoNames id.
    """

    def __init__(self, min_population: int) -> None:
        """Load the GeoNames data and build the lookup tables.

        Args:
            min_population: Smallest population included. Must be 500, 1000, 5000 or 15000.
        """
        gc = geonamescache.GeonamesCache(min_city_population=min_population)
        countries = gc.get_countries()
        states = gc.get_us_states()

        self._country_codes: dict[str, str] = dict(_COUNTRY_ALIASES)
        for code, country in countries.items():
            self._country_codes[normalize(country["name"])] = code
            self._country_codes[code.lower()] = code
            self._country_codes[country["iso3"].lower()] = code
        self._state_codes: dict[str, str] = {}
        for code, state in states.items():
            self._state_codes[normalize(state["name"])] = code
            self._state_codes[code.lower()] = code

        self.by_id: dict[str, Location] = {}
        self._names: dict[str, list[tuple[str, bool]]] = defaultdict(list)
        self._grid: dict[tuple[int, int], list[str]] = defaultdict(list)

        for raw in gc.get_cities().values():
            code = raw["countrycode"]
            country = countries.get(code, {}).get("name", code)
            loc = Location(
                id=str(raw["geonameid"]),
                city=raw["name"],
                region=raw["admin1code"] if code == "US" else None,
                country=country,
                country_code=code,
                latitude=raw["latitude"],
                longitude=raw["longitude"],
                timezone=raw["timezone"],
                population=raw["population"],
            )
            self.by_id[loc.id] = loc
            primary = normalize(loc.city)
            self._names[primary].append((loc.id, True))
            for alt in raw.get("alternatenames", ()):
                key = normalize(alt)
                if key and key != primary and _NAME_OK.match(key):
                    self._names[key].append((loc.id, False))
            self._grid[(math.floor(loc.latitude), math.floor(loc.longitude))].append(loc.id)

        self._sorted_names = sorted(self._names)

    @cached_property
    def countries(self) -> dict[str, str]:
        """Map ISO-2 country codes to country names."""
        return {loc.country_code: loc.country for loc in self.by_id.values()}

    def _rank(self, matches: list[tuple[str, bool]]) -> list[Location]:
        """Remove duplicates and order matches by relevance.

        Args:
            matches: ``(id, is_primary_name)`` pairs.

        Returns:
            Locations, with main-name matches first, then by population (largest first).
        """
        best: dict[str, bool] = {}
        for loc_id, primary in matches:
            best[loc_id] = best.get(loc_id, False) or primary
        return sorted(
            (self.by_id[loc_id] for loc_id in best),
            key=lambda loc: (not best[loc.id], -loc.population, loc.id),
        )

    def _qualifier_filter(self, parts: list[str]) -> tuple[str | None, str | None] | None:
        """Work out the region and country the qualifier parts refer to.

        Args:
            parts: The normalised parts after the city name.

        Returns:
            A ``(country_code, us_state_code)`` pair, either of which may be ``None``.
            Returns ``None`` if a qualifier is not recognised.
        """
        country: str | None = None
        state: str | None = None
        if len(parts) == 2:
            state = self._state_codes.get(parts[0])
            country = self._country_codes.get(parts[1])
            if state is None or country is None:
                return None
            return country, state
        part = parts[0]
        state = self._state_codes.get(part)
        country = self._country_codes.get(part)
        if state is None and country is None:
            return None
        return country, state

    def candidates(self, query: str) -> list[Location]:
        """Find every location matching a free-text query.

        Args:
            query: Text such as ``"Paris"``, ``"Paris, France"`` or ``"New York, NY"``.

        Returns:
            Matching locations, best first. Empty if nothing matches.
        """
        query = query.strip()
        if query.isdigit():
            loc = self.by_id.get(query)
            return [loc] if loc else []
        pieces = [normalize(p) for p in query.split(",")]
        pieces = [p for p in pieces if p]
        if not pieces or len(pieces) > 3:
            return []
        ranked = self._rank(self._names.get(pieces[0], []))
        if len(pieces) == 1:
            return ranked
        wanted = self._qualifier_filter(pieces[1:])
        if wanted is None:
            return []
        country, state = wanted
        return [
            loc
            for loc in ranked
            if (state is not None and loc.country_code == "US" and loc.region == state)
            or (country is not None and loc.country_code == country and (state is None or loc.region == state))
        ]

    def resolve(self, query: str) -> Location | None:
        """Resolve a query to the single best location.

        Args:
            query: Free-text place name or GeoNames id.

        Returns:
            The best match, or ``None`` if nothing matches.
        """
        found = self.candidates(query)
        return found[0] if found else None

    def search(self, query: str) -> list[Location]:
        """Search by exact name and then by name prefix.

        Args:
            query: Free-text place name. A qualifier after a comma narrows the results.

        Returns:
            Exact matches first, then prefix matches (only for queries of at least
            3 characters), each group best first.
        """
        exact = self.candidates(query)
        head, _, tail = query.partition(",")
        prefix = normalize(head)
        if len(prefix) < 3:
            return exact
        seen = {loc.id for loc in exact}
        start = bisect.bisect_left(self._sorted_names, prefix)
        matches: list[tuple[str, bool]] = []
        for key in self._sorted_names[start:]:
            if not key.startswith(prefix):
                break
            if key != prefix:
                matches.extend(self._names[key])
        extra = sorted(
            (loc for loc in self._rank(matches) if loc.id not in seen),
            key=lambda loc: (-loc.population, loc.id),
        )
        if tail.strip():
            wanted = self._qualifier_filter([p for p in (normalize(x) for x in tail.split(",")) if p])
            if wanted is None:
                return exact
            country, state = wanted
            extra = [
                loc
                for loc in extra
                if (state is not None and loc.country_code == "US" and loc.region == state)
                or (country is not None and loc.country_code == country)
            ]
        return exact + extra

    def nearest(self, latitude: float, longitude: float) -> Location | None:
        """Find the known city closest to a coordinate.

        Args:
            latitude: Latitude in decimal degrees.
            longitude: Longitude in decimal degrees.

        Returns:
            The nearest city, or ``None`` if none lies within about 5 degrees.
        """
        cell_lat, cell_lon = math.floor(latitude), math.floor(longitude)
        best: tuple[float, Location] | None = None
        for radius in range(0, 6):
            for dlat in range(-radius, radius + 1):
                for dlon in range(-radius, radius + 1):
                    if max(abs(dlat), abs(dlon)) != radius:
                        continue
                    lon_cell = (cell_lon + dlon + 180) % 360 - 180
                    for loc_id in self._grid.get((cell_lat + dlat, lon_cell), ()):
                        loc = self.by_id[loc_id]
                        dist = haversine_km(latitude, longitude, loc.latitude, loc.longitude)
                        if best is None or dist < best[0]:
                            best = (dist, loc)
            if best is not None and radius >= 1:
                return best[1]
        return best[1] if best else None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two points.

    Args:
        lat1: Latitude of the first point.
        lon1: Longitude of the first point.
        lat2: Latitude of the second point.
        lon2: Longitude of the second point.

    Returns:
        The distance in kilometres.
    """
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


_index: LocationIndex | None = None
_index_lock = threading.Lock()


def get_index() -> LocationIndex:
    """Return the shared location index, building it on first use.

    Returns:
        The process-wide index.
    """
    global _index
    if _index is None:
        with _index_lock:
            if _index is None:
                _index = LocationIndex(settings.min_city_population)
    return _index
