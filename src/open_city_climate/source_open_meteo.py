"""Open-Meteo Historical Weather API (ERA5 reanalysis) source.

Endpoint: https://archive-api.open-meteo.com/v1/archive
No API key required for non-commercial use (< 10,000 calls/day).

Quirks handled here
-------------------
* A multi-coordinate request returns a **list** of payloads; a single-coordinate
  request returns a bare **dict**. Both shapes are normalised to a list.
* The API snaps each requested coordinate to the centre of its ERA5 grid cell
  (~0.25 deg), so the returned ``latitude``/``longitude`` differ from what was
  asked for. Both are kept; the distance is reported downstream.
* ``daily`` aggregation requires an explicit ``timezone``. The API then uses a
  **fixed** UTC offset for the whole range and ignores DST transitions, so for
  cities like New York the offset is wrong for part of the year. The true
  offset is recomputed in the cleaning layer.
* ``sunrise``/``sunset`` are *not* null during polar night / midnight sun --
  the API returns sentinel values (``T00:00``). Flagged downstream.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .config import City, Config
from .fetch import Fetcher, FatalFetchError

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# ERA5 reanalysis is published with roughly a 5-day lag; the last few days may
# be absent or filled from a preliminary run.
ERA5_LAG_DAYS = 5

DAILY_VARS: list[str] = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "apparent_temperature_max",
    "apparent_temperature_min",
    "apparent_temperature_mean",
    "precipitation_sum",
    "rain_sum",
    "snowfall_sum",
    "precipitation_hours",
    "sunrise",
    "sunset",
    "sunshine_duration",
    "daylight_duration",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "wind_direction_10m_dominant",
    "shortwave_radiation_sum",
    "et0_fao_evapotranspiration",
    "weather_code",
]

# The API enforces a data-volume ceiling per request. Probing on 2026-12-29
# showed 6 cities x 20 daily variables x 12 years is accepted while 8 cities
# returns HTTP 400 "Your API call requests too much data". BATCH_SIZE is set
# just under that ceiling and _fetch_batch halves the batch automatically if
# the ceiling is ever hit.
BATCH_SIZE = 6


def resolve_date_range(cfg: Config, *, today: date | None = None) -> tuple[date, date]:
    """Return (start, end) for the weather fetch.

    ``end`` is pulled back by :data:`ERA5_LAG_DAYS` so the pipeline does not
    publish a trailing window of provisional or empty rows.
    """
    today = today or date.today()
    start = date(cfg.year_range[0], 1, 1)
    end = min(today - timedelta(days=ERA5_LAG_DAYS), date(cfg.year_range[1], 12, 31))
    if end < start:
        raise ValueError(f"empty date range: {start} .. {end}")
    return start, end


def _chunks(items: list[Any], size: int) -> list[list[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _fetch_batch(
    batch: list[City],
    start: date,
    end: date,
    fetcher: Fetcher,
) -> list[dict[str, Any]]:
    """Fetch one batch, splitting it in half if the API rejects it as too large."""
    params = {
        "latitude": ",".join(f"{c.latitude:.4f}" for c in batch),
        "longitude": ",".join(f"{c.longitude:.4f}" for c in batch),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily": ",".join(DAILY_VARS),
        "timezone": ",".join(c.timezone for c in batch),
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "timeformat": "iso8601",
    }

    try:
        payload = fetcher.get_json(ARCHIVE_URL, params, subdir="open_meteo")
    except FatalFetchError as exc:
        too_large = "too much data" in (exc.body or "").lower()
        if too_large and len(batch) > 1:
            mid = len(batch) // 2
            return _fetch_batch(batch[:mid], start, end, fetcher) + _fetch_batch(
                batch[mid:], start, end, fetcher
            )
        raise

    # A single-coordinate request returns a dict; normalise to a list.
    payloads = payload if isinstance(payload, list) else [payload]

    if len(payloads) != len(batch):
        raise RuntimeError(
            f"coordinate/payload mismatch: sent {len(batch)} coords, "
            f"got {len(payloads)} payloads"
        )

    return [{"city_id": city.id, "payload": item} for city, item in zip(batch, payloads)]


def fetch_weather(cfg: Config, fetcher: Fetcher) -> list[dict[str, Any]]:
    """Fetch daily weather for every configured city.

    Returns one dict per city with keys ``city_id`` and ``payload``.
    """
    start, end = resolve_date_range(cfg)
    results: list[dict[str, Any]] = []

    for batch in _chunks(cfg.cities, BATCH_SIZE):
        results.extend(_fetch_batch(batch, start, end, fetcher))

    return results
