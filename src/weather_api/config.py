"""Runtime configuration read from environment variables."""

import os
from dataclasses import dataclass, field


def _split_keys(raw: str) -> frozenset[str]:
    """Split a comma-separated list of API keys.

    Args:
        raw: Comma-separated keys, for example ``"key-a,key-b"``.

    Returns:
        The set of non-empty, stripped keys.
    """
    return frozenset(key.strip() for key in raw.split(",") if key.strip())


@dataclass(frozen=True)
class Settings:
    """Service settings.

    Attributes:
        api_keys: Keys accepted in the ``X-API-Key`` header.
        host: Interface the server binds to.
        port: Port the server listens on.
        min_city_population: Smallest city population loaded into the location index.
            GeoNames ships datasets for 500, 1000, 5000 and 15000.
        max_as_of_days: How many days before or after today ``as_of`` may be.
    """

    api_keys: frozenset[str] = field(
        default_factory=lambda: _split_keys(os.environ.get("WEATHER_API_KEYS", "test-key-123"))
    )
    host: str = field(default_factory=lambda: os.environ.get("WEATHER_API_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("WEATHER_API_PORT", "8000")))
    min_city_population: int = field(
        default_factory=lambda: int(os.environ.get("WEATHER_API_MIN_POPULATION", "1000"))
    )
    max_as_of_days: int = 30


settings = Settings()
