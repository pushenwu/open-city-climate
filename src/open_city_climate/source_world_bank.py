"""World Bank Open Data API source (country-level annual indicators).

Endpoint: https://api.worldbank.org/v2
No API key required. Licence: CC BY 4.0.

Quirks handled here
-------------------
* Responses are a two-element list: ``[metadata, rows]``. Error responses are
  instead a single-element list holding ``{"message": [...]}``.
* Multi-country queries **must** use ``;`` as the separator. Using ``,``
  returns ``{"message":[{"id":"120","key":"Invalid value", ...}]}``.
* Indicators get archived without notice (e.g. ``EN.ATM.CO2E.PC``) and then
  return an ``id: 175`` error instead of data. The pipeline surfaces this as a
  hard failure rather than silently producing an empty column.
* ``value`` is frequently ``null`` for the most recent years.
"""

from __future__ import annotations

from typing import Any

from .config import Config
from .fetch import Fetcher, FetchError

# The API caps per_page; 1000 comfortably covers countries x years per indicator.
PER_PAGE = 1000

# World Bank groups countries in chunks to keep URLs sane.
COUNTRY_CHUNK = 20


def _split(payload: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Split a World Bank response into (metadata, rows).

    Raises ``FetchError`` if the payload is an API error message.
    """
    if not isinstance(payload, list) or not payload:
        raise FetchError(f"unexpected World Bank payload shape: {type(payload).__name__}")

    if len(payload) == 1 and isinstance(payload[0], dict) and "message" in payload[0]:
        msgs = payload[0]["message"]
        detail = "; ".join(f"{m.get('key')}: {m.get('value')}" for m in msgs)
        raise FetchError(f"World Bank API error: {detail}")

    if len(payload) < 2:
        raise FetchError("World Bank payload missing data section")

    meta, rows = payload[0], payload[1]
    if rows is None:
        rows = []
    return meta, rows


def fetch_indicators(cfg: Config, fetcher: Fetcher) -> list[dict[str, Any]]:
    """Fetch every configured indicator for every covered country.

    Returns a flat list of raw row dicts exactly as the API returned them.
    """
    countries = cfg.countries
    y0, y1 = cfg.wb_year_range
    rows: list[dict[str, Any]] = []

    for chunk_start in range(0, len(countries), COUNTRY_CHUNK):
        chunk = countries[chunk_start : chunk_start + COUNTRY_CHUNK]
        for ind in cfg.indicators:
            params = {
                "format": "json",
                "per_page": PER_PAGE,
                "date": f"{y0}:{y1}",
            }
            url = f"{cfg.wb_endpoint}/country/{';'.join(chunk)}/indicator/{ind.id}"
            payload = fetcher.get_json(url, params, subdir="world_bank")
            meta, data = _split(payload)

            expected = len(chunk) * (y1 - y0 + 1)
            if len(data) < expected:
                # Not fatal: the API omits rows for country/indicator pairs that
                # have no data at all. Recorded in the quality report instead.
                pass

            for r in data:
                r["_indicator_id"] = ind.id
                rows.append(r)

    return rows


def fetch_country_metadata(cfg: Config, fetcher: Fetcher) -> list[dict[str, Any]]:
    """Fetch country metadata (region, income level, capital, coordinates)."""
    countries = cfg.countries
    out: list[dict[str, Any]] = []
    for chunk_start in range(0, len(countries), COUNTRY_CHUNK):
        chunk = countries[chunk_start : chunk_start + COUNTRY_CHUNK]
        params = {"format": "json", "per_page": PER_PAGE}
        url = f"{cfg.wb_endpoint}/country/{';'.join(chunk)}"
        payload = fetcher.get_json(url, params, subdir="world_bank_meta")
        _, data = _split(payload)
        out.extend(data)
    return out
