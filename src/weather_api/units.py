"""Unit systems and conversions.

All weather data is stored in metric units: °C, km/h, mm, km and hPa.
Conversions to imperial happen only when a response is built.
"""

from enum import StrEnum


class Units(StrEnum):
    """Unit systems a caller can request."""

    METRIC = "metric"
    IMPERIAL = "imperial"


UNIT_LABELS: dict[Units, dict[str, str]] = {
    Units.METRIC: {
        "temperature": "°C",
        "speed": "km/h",
        "precipitation": "mm",
        "distance": "km",
        "pressure": "hPa",
    },
    Units.IMPERIAL: {
        "temperature": "°F",
        "speed": "mph",
        "precipitation": "in",
        "distance": "mi",
        "pressure": "inHg",
    },
}


def temperature(celsius: float, units: Units) -> float:
    """Convert a temperature.

    Args:
        celsius: Temperature in °C.
        units: Target unit system.

    Returns:
        The temperature in °C or °F, rounded to 1 decimal place.
    """
    value = celsius * 9 / 5 + 32 if units is Units.IMPERIAL else celsius
    return round(value, 1)


def speed(kph: float, units: Units) -> float:
    """Convert a speed.

    Args:
        kph: Speed in km/h.
        units: Target unit system.

    Returns:
        The speed in km/h or mph, rounded to 1 decimal place.
    """
    value = kph * 0.621371 if units is Units.IMPERIAL else kph
    return round(value, 1)


def precipitation(mm: float, units: Units) -> float:
    """Convert a precipitation amount.

    Args:
        mm: Amount in millimetres.
        units: Target unit system.

    Returns:
        The amount in mm (1 decimal place) or inches (2 decimal places).
    """
    if units is Units.IMPERIAL:
        return round(mm / 25.4, 2)
    return round(mm, 1)


def distance(km: float, units: Units) -> float:
    """Convert a distance.

    Args:
        km: Distance in kilometres.
        units: Target unit system.

    Returns:
        The distance in km or miles, rounded to 1 decimal place.
    """
    value = km * 0.621371 if units is Units.IMPERIAL else km
    return round(value, 1)


def pressure(hpa: float, units: Units) -> float:
    """Convert an air pressure.

    Args:
        hpa: Pressure in hectopascals.
        units: Target unit system.

    Returns:
        The pressure in hPa (1 decimal place) or inHg (2 decimal places).
    """
    if units is Units.IMPERIAL:
        return round(hpa * 0.0295300, 2)
    return round(hpa, 1)
