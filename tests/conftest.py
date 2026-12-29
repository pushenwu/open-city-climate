"""Shared fixtures: synthetic payloads that reproduce the real API's quirks."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from open_city_climate.config import City, Config, Indicator  # noqa: E402


@pytest.fixture
def cities() -> list[City]:
    return [
        City(
            id="testville",
            name="Testville",
            name_zh="测试城",
            country_iso3="TST",
            latitude=39.9042,
            longitude=116.4074,
            timezone="Asia/Shanghai",
        ),
        City(
            id="polaris",
            name="Polaris",
            name_zh="极地城",
            country_iso3="NOR",
            latitude=78.2232,
            longitude=15.6267,
            timezone="Arctic/Longyearbyen",
        ),
        City(
            id="dst_city",
            name="DST City",
            name_zh="夏令时城",
            country_iso3="USA",
            latitude=40.7128,
            longitude=-74.0060,
            timezone="America/New_York",
        ),
    ]


@pytest.fixture
def indicators() -> list[Indicator]:
    return [
        Indicator(
            id="NY.GDP.PCAP.CD",
            name="gdp_per_capita_usd",
            label="GDP per capita (current US$)",
            unit="USD",
            plausible_range=(0.0, 250000.0),
        ),
        Indicator(
            id="SP.POP.TOTL",
            name="population_total",
            label="Population, total",
            unit="persons",
            plausible_range=(0.0, 2_000_000_000.0),
        ),
    ]


@pytest.fixture
def cfg(cities, indicators) -> Config:
    return Config(
        cities=cities,
        indicators=indicators,
        year_range=(2024, 2024),
        wb_endpoint="https://api.worldbank.org/v2",
        wb_year_range=(2023, 2024),
        raw_dir=Path("unused-raw"),
        processed_dir=Path("unused-processed"),
        docs_dir=Path("unused-docs"),
    )


def make_payload(
    dates: list[str],
    *,
    lat: float = 39.89455,
    lon: float = 116.35983,
    elevation: float = 47.0,
    utc_offset: int = 28800,
    timezone: str = "Asia/Shanghai",
    overrides: dict | None = None,
) -> dict:
    """Build a payload shaped exactly like an Open-Meteo archive response."""
    n = len(dates)
    zeros = [0.0] * n
    daily = {
        "time": dates,
        "temperature_2m_max": [10.0] * n,
        "temperature_2m_min": [2.0] * n,
        "temperature_2m_mean": [6.0] * n,
        "apparent_temperature_max": [9.0] * n,
        "apparent_temperature_min": [1.0] * n,
        "apparent_temperature_mean": [5.0] * n,
        "precipitation_sum": zeros,
        "rain_sum": zeros,
        "snowfall_sum": zeros,
        "precipitation_hours": zeros,
        "sunrise": [f"{d}T06:30" for d in dates],
        "sunset": [f"{d}T18:30" for d in dates],
        "sunshine_duration": [28800.0] * n,
        "daylight_duration": [43200.0] * n,
        "wind_speed_10m_max": [12.0] * n,
        "wind_gusts_10m_max": [20.0] * n,
        "wind_direction_10m_dominant": [180] * n,
        "shortwave_radiation_sum": [15.0] * n,
        "et0_fao_evapotranspiration": [3.0] * n,
        "weather_code": [1] * n,
    }
    if overrides:
        for k, v in overrides.items():
            daily[k] = v

    return {
        "latitude": lat,
        "longitude": lon,
        "elevation": elevation,
        "utc_offset_seconds": utc_offset,
        "timezone": timezone,
        "daily_units": {},
        "daily": daily,
    }
