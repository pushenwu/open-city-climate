"""Tests for the World Bank cleaning layer."""

from __future__ import annotations

import pandas as pd
import pytest

from open_city_climate.clean_indicators import clean_country_metadata, clean_indicators


def row(iso3: str, indicator: str, year: int, value, *, country="Testland"):
    return {
        "indicator": {"id": indicator, "value": f"{indicator} label"},
        "country": {"id": iso3[:2], "value": country},
        "countryiso3code": iso3,
        "date": str(year),
        "value": value,
        "unit": "",
        "obs_status": "",
        "decimal": 0,
        "_indicator_id": indicator,
    }


# -- grid materialisation ---------------------------------------------------

def test_full_grid_is_materialised(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    expected = len(cfg.countries) * len(cfg.indicators) * 2  # 2023..2024
    assert len(df) == expected


def test_absent_observation_becomes_explicit_null(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    missing = df[df["is_missing"]]
    assert len(missing) == len(df) - 1
    assert missing["value"].isna().all()


def test_present_value_not_missing(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    hit = df[
        (df["country_iso3"] == "TST")
        & (df["indicator_id"] == "NY.GDP.PCAP.CD")
        & (df["year"] == 2023)
    ]
    assert len(hit) == 1
    assert hit["value"].iloc[0] == 1000.0
    assert bool(hit["is_missing"].iloc[0]) is False


# -- filtering --------------------------------------------------------------

def test_aggregate_rows_without_iso3_are_dropped(cfg):
    raw = [
        row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0),
        row("", "NY.GDP.PCAP.CD", 2023, 5000.0, country="World"),
    ]
    df = clean_indicators(raw, cfg)
    assert set(df["country_iso3"]) == set(cfg.countries)


def test_uncovered_countries_are_dropped(cfg):
    raw = [
        row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0),
        row("ZZZ", "NY.GDP.PCAP.CD", 2023, 1000.0, country="Elsewhere"),
    ]
    df = clean_indicators(raw, cfg)
    assert "ZZZ" not in set(df["country_iso3"])


def test_duplicate_rows_are_deduped(cfg):
    raw = [
        row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0),
        row("TST", "NY.GDP.PCAP.CD", 2023, 2000.0),
    ]
    df = clean_indicators(raw, cfg)
    hit = df[
        (df["country_iso3"] == "TST")
        & (df["indicator_id"] == "NY.GDP.PCAP.CD")
        & (df["year"] == 2023)
    ]
    assert len(hit) == 1
    assert hit["value"].iloc[0] == 1000.0  # keep="first"


def test_null_value_from_api_is_missing(cfg):
    raw = [row("TST", "SP.POP.TOTL", 2024, None)]
    df = clean_indicators(raw, cfg)
    hit = df[(df["indicator_id"] == "SP.POP.TOTL") & (df["year"] == 2024)]
    assert bool(hit["is_missing"].iloc[0]) is True


def test_unparseable_year_is_dropped(cfg):
    raw = [
        row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0),
        {**row("TST", "NY.GDP.PCAP.CD", 2023, 1.0), "date": "not-a-year"},
    ]
    df = clean_indicators(raw, cfg)
    assert len(df) == len(cfg.countries) * len(cfg.indicators) * 2


# -- plausibility -----------------------------------------------------------

def test_out_of_plausible_range_flagged(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 9_999_999.0)]
    df = clean_indicators(raw, cfg)
    hit = df[(df["indicator_id"] == "NY.GDP.PCAP.CD") & (df["value"].notna())]
    assert bool(hit["out_of_plausible_range"].iloc[0]) is True


def test_in_range_not_flagged(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    hit = df[(df["indicator_id"] == "NY.GDP.PCAP.CD") & (df["value"].notna())]
    assert bool(hit["out_of_plausible_range"].iloc[0]) is False


def test_missing_never_flagged_out_of_range(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    assert not df.loc[df["is_missing"], "out_of_plausible_range"].any()


# -- metadata ---------------------------------------------------------------

def test_indicator_metadata_attached(cfg):
    raw = [row("TST", "NY.GDP.PCAP.CD", 2023, 1000.0)]
    df = clean_indicators(raw, cfg)
    hit = df[df["indicator_id"] == "NY.GDP.PCAP.CD"].iloc[0]
    assert hit["indicator_name"] == "gdp_per_capita_usd"
    assert hit["unit"] == "USD"


def test_empty_input_raises(cfg):
    with pytest.raises(RuntimeError):
        clean_indicators([], cfg)


# -- country dimension ------------------------------------------------------

def test_country_metadata_cleaned(cfg):
    raw = [
        {
            "id": "TST",
            "iso2Code": "TS",
            "name": "Testland",
            "region": {"value": "East Asia & Pacific"},
            "incomeLevel": {"value": "Upper middle income"},
            "lendingType": {"value": "IBRD"},
            "capitalCity": "Testville",
            "longitude": "116.286",
            "latitude": "40.0495",
        }
    ]
    df = clean_country_metadata(raw, cfg)
    row_ = df[df["country_iso3"] == "TST"].iloc[0]
    assert row_["country_iso2"] == "TS"
    assert row_["region"] == "East Asia & Pacific"
    assert row_["wb_longitude"] == pytest.approx(116.286)
    assert row_["capital_city"] == "Testville"


def test_country_metadata_backfills_missing(cfg):
    df = clean_country_metadata([], cfg)
    assert set(df["country_iso3"]) == set(cfg.countries)


def test_country_metadata_ignores_uncovered(cfg):
    raw = [{"id": "ZZZ", "iso2Code": "ZZ", "name": "Elsewhere"}]
    df = clean_country_metadata(raw, cfg)
    assert "ZZZ" not in set(df["country_iso3"])


def test_blank_capital_becomes_null(cfg):
    raw = [{"id": "TST", "iso2Code": "TS", "name": "Testland", "capitalCity": "  "}]
    df = clean_country_metadata(raw, cfg)
    assert pd.isna(df[df["country_iso3"] == "TST"]["capital_city"].iloc[0])
