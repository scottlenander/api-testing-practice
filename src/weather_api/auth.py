"""API key authentication."""

from fastapi import Security
from fastapi.security import APIKeyHeader

from weather_api.config import settings
from weather_api.errors import ApiError

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Check the ``X-API-Key`` header.

    Args:
        api_key: Value of the ``X-API-Key`` header, if sent.

    Returns:
        The accepted key.

    Raises:
        ApiError: 401 if the header is missing, 403 if the key is not recognised.
    """
    if not api_key:
        raise ApiError(401, "missing_api_key", "The X-API-Key header is required.")
    if api_key not in settings.api_keys:
        raise ApiError(403, "invalid_api_key", "The API key is not valid.")
    return api_key
