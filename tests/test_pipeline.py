"""End-to-end pipeline test with a stubbed network layer.

Runs the real clean / merge / validate / report code path against synthetic
payloads shaped exactly like the live APIs, so wiring bugs surface without
spending API quota.
"""

from __future__ import annotations

import dataclasses

import pandas as pd
import pytest
from conftest import make_payload

from open_city_climate import cli
from open_city_climate.config import load_config
from open_city_climate.report import OUTPUT_FILENAMES, TABLE_DOCS, column_docs


@pytest.fixture
def wired(tmp_path, monkeypatch):
    """Point the pipeline at a temp dir and stub every network call."""
    base = load_config()
    cfg = dataclasses.replace(
        base,
        raw_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        docs_dir=tmp_path / "docs",
    )

    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    raw_weather = []
    for city in cfg.cities:
        payload = make_payload(
            dates,
            lat=city.latitude,
            lon=city.longitude,
            utc_offset=28800,
            timezone=city.timezone,
        )
        raw_weather.append({"city_id": city.id, "payload": payload})

    raw_ind = []
    for iso3 in cfg.countries:
        for ind in cfg.indicators:
            for year in range(cfg.wb_year_range[0], cfg.wb_year_range[1] + 1):
                raw_ind.append(
                    {
                        "indicator": {"id": ind.id, "value": ind.label},
                        "country": {"id": iso3[:2], "value": f"Country {iso3}"},
                        "countryiso3code": iso3,
                        "date": str(year),
                        "value": 100.0 + year - 2000,
                        "unit": "",
                        "obs_status": "",
                        "decimal": 0,
                        "_indicator_id": ind.id,
                    }
                )

    raw_meta = [
        {
            "id": iso3,
            "iso2Code": iso3[:2],
            "name": f"Country {iso3}",
            "region": {"value": "Test Region"},
            "incomeLevel": {"value": "Test Income"},
            "lendingType": {"value": "IBRD"},
            "capitalCity": "Capital",
            "longitude": "10.0",
            "latitude": "20.0",
        }
        for iso3 in cfg.countries
    ]

    monkeypatch.setattr(cli, "load_config", lambda: cfg)
    monkeypatch.setattr(cli, "fetch_weather", lambda c, f: raw_weather)
    monkeypatch.setattr(cli, "fetch_indicators", lambda c, f: raw_ind)
    monkeypatch.setattr(cli, "fetch_country_metadata", lambda c, f: raw_meta)
    return cfg


def test_build_succeeds(wired):
    assert cli.build() == 0


def test_build_writes_all_outputs(wired):
    cli.build()
    for name in TABLE_DOCS:
        assert (wired.processed_dir / OUTPUT_FILENAMES[name]).exists(), name


def test_build_writes_reports(wired):
    cli.build()
    assert (wired.docs_dir / "DATA_DICTIONARY.md").exists()
    assert (wired.docs_dir / "QUALITY_REPORT.md").exists()


def test_build_writes_dashboard(wired):
    cli.build()
    dash = wired.docs_dir / "dashboard.html"
    assert dash.exists()
    text = dash.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in text
    assert "const DATA = {" in text


def test_build_writes_manifest(wired):
    cli.build()
    assert (wired.raw_dir / "manifest.json").exists()


def test_weather_output_row_count(wired):
    cli.build()
    weather = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["weather_daily"])
    assert len(weather) == len(wired.cities) * 3


def test_city_level_columns_not_denormalised(wired):
    """City attributes belong in city_dim, not repeated on every daily row."""
    cli.build()
    weather = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["weather_daily"])
    for col in ("timezone", "grid_latitude", "grid_longitude", "grid_elevation_m"):
        assert col not in weather.columns, col


def test_city_dim_still_carries_city_level_columns(wired):
    cli.build()
    dim = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["city_dim"])
    for col in ("timezone", "grid_latitude", "grid_longitude", "grid_elevation_m"):
        assert col in dim.columns, col


def test_daily_table_is_gzipped(wired):
    cli.build()
    path = wired.processed_dir / OUTPUT_FILENAMES["weather_daily"]
    assert path.suffix == ".gz"
    with path.open("rb") as fh:
        assert fh.read(2) == b"\x1f\x8b"


def test_weather_primary_key_unique(wired):
    cli.build()
    weather = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["weather_daily"])
    assert not weather.duplicated(subset=["city_id", "date"]).any()


def test_indicator_grid_complete(wired):
    cli.build()
    ind = pd.read_csv(wired.processed_dir / "country_indicators.csv")
    years = wired.wb_year_range[1] - wired.wb_year_range[0] + 1
    expected = len(wired.countries) * len(wired.indicators) * years
    assert len(ind) == expected


def test_annual_row_count(wired):
    cli.build()
    annual = pd.read_csv(wired.processed_dir / "city_climate_annual.csv")
    assert len(annual) == len(wired.cities)


def test_all_output_columns_are_documented(wired):
    """Every published column must have a curated description."""
    cli.build()
    docs = column_docs(wired)
    for name in TABLE_DOCS:
        df = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES[name])
        undocumented = [c for c in df.columns if c not in docs]
        assert not undocumented, f"{name}: {undocumented}"


def test_all_output_tables_are_described(wired):
    cli.build()
    for name in TABLE_DOCS:
        df = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES[name])
        assert len(df) > 0, name


def test_data_dictionary_mentions_every_table(wired):
    cli.build()
    text = (wired.docs_dir / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    for name in TABLE_DOCS:
        assert f"`{OUTPUT_FILENAMES[name]}`" in text


def test_quality_report_has_sections(wired):
    cli.build()
    text = (wired.docs_dir / "QUALITY_REPORT.md").read_text(encoding="utf-8")
    for section in ("Check results", "Indicator completeness", "Known limitations"):
        assert section in text


def test_build_is_idempotent(wired):
    """A second run must reuse the cache and produce identical outputs."""
    assert cli.build() == 0
    first = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["weather_daily"])
    assert cli.build() == 0
    second = pd.read_csv(wired.processed_dir / OUTPUT_FILENAMES["weather_daily"])
    pd.testing.assert_frame_equal(first, second)
