"""In-memory store of generated forecasts.

Forecasts are keyed by ``(location id, issue date)`` and live until the process exits or
they are cleared. The store keeps results consistent within a session. A forecast for a
later issue date is derived from the latest earlier one, so forecasts change the way real
ones do.
"""

import threading
from datetime import date

from weather_api.generator import FORECAST_DAYS, ForecastSnapshot, generate
from weather_api.locations import Location


class ForecastStore:
    """Thread-safe store of forecast snapshots."""

    def __init__(self) -> None:
        """Create an empty store."""
        self._items: dict[tuple[str, date], ForecastSnapshot] = {}
        self._lock = threading.Lock()

    def _latest_before(self, location: Location, issue_date: date) -> ForecastSnapshot | None:
        """Find the newest stored forecast issued before a date that still overlaps it.

        Args:
            location: The location.
            issue_date: The date of the forecast being created.

        Returns:
            The earlier forecast, or ``None`` if there isn't one.
        """
        earlier = [
            snap
            for (loc_id, issued), snap in self._items.items()
            if loc_id == location.id and 0 < (issue_date - issued).days < FORECAST_DAYS
        ]
        return max(earlier, key=lambda s: s.issue_date) if earlier else None

    def get_or_create(self, location: Location, issue_date: date) -> ForecastSnapshot:
        """Return the stored forecast, generating it on first request.

        Args:
            location: The location.
            issue_date: Local date the forecast is "as of".

        Returns:
            The forecast.
        """
        key = (location.id, issue_date)
        with self._lock:
            snap = self._items.get(key)
            if snap is None:
                snap = generate(location, issue_date, self._latest_before(location, issue_date))
                self._items[key] = snap
            return snap

    def regenerate(self, location: Location, issue_date: date) -> ForecastSnapshot:
        """Replace a forecast with a revised one, as if the provider had published an update.

        Args:
            location: The location.
            issue_date: Local date the forecast is "as of".

        Returns:
            The new forecast.
        """
        key = (location.id, issue_date)
        with self._lock:
            previous = self._items.get(key) or self._latest_before(location, issue_date)
            snap = generate(location, issue_date, previous)
            self._items[key] = snap
            return snap

    def list(self) -> list[ForecastSnapshot]:
        """List every stored forecast.

        Returns:
            Forecasts ordered by location name, then issue date.
        """
        with self._lock:
            items = list(self._items.values())
        return sorted(items, key=lambda s: (s.location.name, s.issue_date))

    def clear(self, location_id: str | None = None) -> int:
        """Remove stored forecasts.

        Args:
            location_id: Only remove this location's forecasts. ``None`` removes everything.

        Returns:
            The number of forecasts removed.
        """
        with self._lock:
            keys = [k for k in self._items if location_id is None or k[0] == location_id]
            for key in keys:
                del self._items[key]
            return len(keys)

    def __len__(self) -> int:
        """Return the number of stored forecasts."""
        return len(self._items)


store = ForecastStore()
