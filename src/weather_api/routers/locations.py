"""Location lookup."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from weather_api.deps import location_out, resolve_location
from weather_api.locations import Location, get_index
from weather_api.models import LocationOut, SearchResponse

router = APIRouter(prefix="/locations", tags=["locations"])


@router.get("/resolve", response_model=LocationOut)
def resolve(location: Annotated[Location, Depends(resolve_location)]) -> LocationOut:
    """Show which place a ``location`` (or ``lat``/``lon``) resolves to.

    Weather endpoints resolve locations the same way.

    Args:
        location: The resolved location.

    Returns:
        The location.
    """
    return location_out(location)


@router.get("/search", response_model=SearchResponse)
def search(
    q: Annotated[
        str,
        Query(
            min_length=1,
            max_length=200,
            description='Place name, optionally qualified ("Springfield", "Springfield, IL"). '
            "Exact name matches come first, then names starting with the text "
            "(3+ characters), largest population first.",
        ),
    ],
    limit: Annotated[int, Query(ge=1, le=50, description="Page size (1–50).")] = 10,
    offset: Annotated[int, Query(ge=0, description="Number of results to skip.")] = 0,
) -> SearchResponse:
    """Search for places by name, one page at a time.

    Args:
        q: Search text.
        limit: Page size.
        offset: Number of results to skip.

    Returns:
        One page of matches plus paging information.
    """
    matches = get_index().search(q)
    page = matches[offset : offset + limit]
    more = offset + limit < len(matches)
    return SearchResponse(
        query=q,
        total=len(matches),
        limit=limit,
        offset=offset,
        next_offset=offset + len(page) - 1 if more else None,
        results=[location_out(loc) for loc in page],
    )
