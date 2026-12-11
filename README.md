# api-testing-practice

A purposely faulty API to practise testing for bugs.

**Weather Testing API** serves simulated weather for any real city. The locations are real
(GeoNames data, about 170,000 cities). The weather is fake but realistic and stays
consistent within a session. **A few endpoints contain subtle bugs of the kind found in real
APIs.** Your job is to find them by writing tests against the contract below. There is no
answer key.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14.

```bash
uv sync
uv run weather-api            # http://127.0.0.1:8000, interactive docs at /docs
curl -H "X-API-Key: test-key-123" "http://127.0.0.1:8000/v1/weather/current?location=Paris,%20France"
```

### Docker

```bash
docker compose up --build -d   # http://localhost:8000
docker compose ps              # STATUS shows (healthy) once ready
docker compose down
```

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `WEATHER_API_KEYS` | `test-key-123` | Comma-separated list of valid API keys |
| `WEATHER_API_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Interface to bind to |
| `WEATHER_API_PORT` | `8000` | Port |
| `WEATHER_API_MIN_POPULATION` | `1000` | Smallest city population loaded (500, 1000, 5000 or 15000) |

## The contract

### Authentication
Every `/v1/...` endpoint requires an `X-API-Key` header.

| Situation | Status | `error.code` |
|---|---|---|
| Header missing | 401 | `missing_api_key` |
| Key not recognised | 403 | `invalid_api_key` |

`GET /health` needs no key.

### Errors
Every error has the same shape:

```json
{"error": {"code": "location_not_found", "message": "No location matches 'Atlantis'.", "details": [...]}}
```

| Status | `error.code` | When |
|---|---|---|
| 404 | `location_not_found` | The location does not resolve |
| 404 | `not_found` | Unknown path |
| 422 | `validation_error` | A query parameter is missing, malformed or out of range. `details` lists which |

### Locations
Weather endpoints take either `location` or `lat` and `lon`. If both are given, `location` wins.

- `location`: `"City"`, `"City, ST"` (US state code or name), `"City, Country"` (name,
  ISO-2 or ISO-3 code), `"City, ST, Country"`, or a GeoNames `id`. Matching ignores case,
  accents and hyphens.
- If several places match, exact matches on a city's main name come first, then larger
  populations. For example, "Paris" means Paris, France, and "Springfield" means the
  largest Springfield.
- `lat` (−90 to 90) and `lon` (−180 to 180) resolve to the nearest known city. Both must be
  given together.

Every weather response includes the resolved `location`: `id`, `name`, `city`, `region`,
`country`, `country_code`, `latitude`, `longitude`, `timezone` and `population`.

### Units
`units=metric` (default) or `units=imperial`. These apply to **every** temperature, speed,
precipitation, distance and pressure value in the response. The `units` object in the
response gives the labels.

| Quantity | metric | imperial |
|---|---|---|
| temperature | °C | °F |
| speed (wind and gusts) | km/h | mph |
| precipitation | mm | in |
| distance (visibility) | km | mi |
| pressure | hPa | inHg |

### Times
All timestamps are ISO 8601 in the **location's local time zone**, with the UTC offset
(for example `2026-12-10T14:00:00+01:00`). `forecast.issued_at` is in UTC.

### Forecast store: consistency and changing forecasts
- The first request for a location and date generates a forecast and stores it in memory.
  Later requests for the same location and date return the same data until the server
  restarts or the forecast is cleared or regenerated.
- All weather endpoints for a location and date read the **same** stored forecast, so their
  numbers agree. `forecast.forecast_id` identifies it.
- `as_of=YYYY-MM-DD` (within 30 days of today at the location) simulates another date. The
  "current" hour is the current local time of day on that date. A forecast for a later date
  is derived from the most recent earlier one, with drift that grows with lead time.
  `forecast.revised_from` links them.
- `forecast.revision` is 1 for a new forecast and goes up each time it is regenerated.

### Endpoints

| Method and path | Description |
|---|---|
| `GET /health` | `status`, `version`, `stored_forecasts`, `locations_loaded` |
| `GET /v1/locations/resolve` | Shows which place `location` or `lat`/`lon` resolves to |
| `GET /v1/locations/search?q=&limit=&offset=` | Paged search; see below |
| `GET /v1/weather/current` | Conditions for the current local hour |
| `GET /v1/forecast/hourly?hours=` | `hours` entries (1–48, default 24), one per hour, starting with the current hour |
| `GET /v1/forecast/3day` | 3 daily entries starting with today (or `as_of`) |
| `GET /v1/forecast/7day` | 7 daily entries starting with today (or `as_of`) |
| `GET /v1/precipitation?hours=` | Window of 1–48 hours (default 24) from the current hour: hourly probability, amount and type, plus a summary |
| `GET /v1/wind?hours=` | Current wind plus 1–48 hourly entries (default 12): speed, gust, direction in degrees and as a 16-point compass direction |
| `GET /v1/humidity` | Current relative humidity, dew point and comfort level, plus today's min, max and average |
| `GET /v1/air-quality` | Current US EPA AQI, category, main pollutant and concentrations, plus each of the next 3 days' highest AQI. Ignores `units` |
| `GET /v1/astronomy?date=` | Sunrise, sunset, solar noon and day length for a local date (default today; within 365 days of today) |
| `GET /v1/admin/forecasts` | List stored forecasts |
| `DELETE /v1/admin/forecasts?location=` | Clear stored forecasts (all of them, or one location's) and return `{"deleted": n}` |
| `POST /v1/admin/forecasts/regenerate?location=&as_of=` | Publish a revised forecast. `forecast_id` changes and `revision` goes up |

#### Details
- **Current:** `wind_direction` is 0–359 degrees, the direction the wind blows *from*.
  `wind_direction_cardinal` is the nearest of N, NNE, NE, …, NNW. `cloud_cover`, `humidity`
  and `precipitation_probability` are percentages.
- **Daily entries:** `high` and `low` are the day's highest and lowest hourly temperatures.
  `precipitation_probability` is the day's highest hourly value. `precipitation` is the
  day's total. `condition` is the dominant daytime condition.
- **Precipitation:** `summary.total` is the sum of the hourly amounts. Imperial values may
  differ by 0.01 in because of rounding. `summary.type` is the type contributing the most
  precipitation, or `none` if there is none.
- **Humidity comfort level** by dew point (°C): below 10 `Dry`, below 16 `Comfortable`,
  below 18 `Slightly humid`, below 21 `Humid`, below 24 `Very humid`, otherwise
  `Oppressive`.
- **Air quality:** standard US EPA breakpoints and categories (`Good`, `Moderate`,
  `Unhealthy for Sensitive Groups`, `Unhealthy`, `Very Unhealthy`, `Hazardous`). The AQI is
  the highest of the PM2.5, PM10, O3 and NO2 sub-indexes. `main_pollutant` names the one
  that sets it.
- **Astronomy:** all times are on the requested local date, in local time.
  `day_length_seconds` is the time from sunrise to sunset, and `day_length` shows it as
  `HH:MM:SS`. During polar night or midnight sun, `sunrise` and `sunset` are null, `polar`
  is `polar_night` or `midnight_sun`, and the day length is 0 or 24 h.
- **Search:** results are ordered with exact name matches first, then names starting with
  the text (queries of 3 or more characters), largest population first. `limit` is 1–50
  (default 10) and `offset` is 0 or more. `total` counts every match. `next_offset` is the
  `offset` to request for the next page, or `null` on the last page.

## Writing tests

`tests/` is empty on purpose. `pytest` and `httpx` are already installed as dev
dependencies, and `testcontainers` is available for running the suite against Docker.
A good start is to point the tests at a `BASE_URL` environment variable, so the same suite
can run against a local server or a container:

```bash
BASE_URL=http://localhost:8000 uv run pytest
```
