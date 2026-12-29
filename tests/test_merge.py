"""Tests for aggregation and the cross-source merge."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from open_city_climate.merge import aggregate_annual, merge_annual, pivot_indicators


def _daily(n_days: int = 365, start: str = "2024-01-01", **overrides) -> pd.DataFrame:
    dates = pd.date_range(start, periods=n_days, freq="D")
    n = len(dates)
    df = pd.DataFrame(
        {
            "city_id": ["testville"] * n,
            "date": dates,
            "year": dates.year,
            "temperature_2m_mean": [10.0] * n,
            "temperature_2m_max": [15.0] * n,
            "temperature_2m_min": [5.0] * n,
            "temperature_range_c": [10.0] * n,
            "apparent_temperature_mean": [9.0] * n,
            "precipitation_sum": [0.0] * n,
            "rain_sum": [0.0] * n,
            "snowfall_sum": [0.0] * n,
            "sunshine_hours": [6.0] * n,
            "daylight_hours": [12.0] * n,
            "wind_speed_10m_max": [10.0] * n,
            "wind_gusts_10m_max": [20.0] * n,
            "shortwave_radiation_sum": [15.0] * n,
            "et0_fao_evapotranspiration": [3.0] * n,
            "is_precip_day": [False] * n,
            "is_snow_day": [False] * n,
            "qc_flag_count": [0] * n,
        }
    )
    for k, v in overrides.items():
        df[k] = v
    return df


# -- aggregation ------------------------------------------------------------

def test_aggregate_row_count():
    out = aggregate_annual(_daily())
    assert len(out) == 1
    assert out["city_id"].iloc[0] == "testville"
    assert out["year"].iloc[0] == 2024


def test_aggregate_basic_stats():
    out = aggregate_annual(_daily(366))
    row = out.iloc[0]
    assert row["days_observed"] == 366
    assert row["temp_mean_c"] == pytest.approx(10.0)
    assert row["temp_max_c"] == pytest.approx(15.0)
    assert row["temp_min_c"] == pytest.approx(5.0)
    assert row["sunshine_hours_total"] == pytest.approx(6.0 * 366)


def test_leap_year_expected_days():
    out = aggregate_annual(_daily(366))
    assert out["expected_days"].iloc[0] == 366


def test_non_leap_expected_days():
    out = aggregate_annual(_daily(365, start="2023-01-01"))
    assert out["expected_days"].iloc[0] == 365


def test_coverage_pct_partial_year():
    out = aggregate_annual(_daily(100))
    assert out["coverage_pct"].iloc[0] == pytest.approx(100 / 366 * 100, abs=0.01)


def test_heating_degree_days():
    # Mean temp 10 C, base 18 C -> 8 HDD per day.
    out = aggregate_annual(_daily(10))
    assert out["heating_degree_days"].iloc[0] == pytest.approx(8.0 * 10)


def test_cooling_degree_days():
    out = aggregate_annual(_daily(10, temperature_2m_mean=[25.0] * 10))
    assert out["cooling_degree_days"].iloc[0] == pytest.approx(7.0 * 10)
    assert out["heating_degree_days"].iloc[0] == pytest.approx(0.0)


def test_hot_and_frost_days():
    out = aggregate_annual(
        _daily(4, temperature_2m_max=[35.0, 20.0, 31.0, 10.0],
               temperature_2m_min=[2.0, -3.0, 1.0, -1.0])
    )
    assert out["hot_days"].iloc[0] == 2
    assert out["frost_days"].iloc[0] == 2


def test_precip_days_counted():
    out = aggregate_annual(_daily(5, is_precip_day=[True, False, True, False, True]))
    assert out["precip_days"].iloc[0] == 3


def test_qc_flagged_days_counted():
    out = aggregate_annual(_daily(5, qc_flag_count=[0, 2, 0, 1, 0]))
    assert out["qc_flagged_days"].iloc[0] == 2


def test_days_with_temperature_counts_non_null():
    out = aggregate_annual(_daily(4, temperature_2m_mean=[10.0, np.nan, 10.0, np.nan]))
    assert out["days_with_temperature"].iloc[0] == 2


def test_null_temps_do_not_create_hdd():
    out = aggregate_annual(_daily(3, temperature_2m_mean=[np.nan] * 3))
    assert out["heating_degree_days"].iloc[0] == pytest.approx(0.0)


# -- pivot ------------------------------------------------------------------

def test_pivot_indicators_shape():
    ind = pd.DataFrame(
        {
            "country_iso3": ["TST", "TST"],
            "indicator_name": ["gdp_per_capita_usd", "population_total"],
            "year": [2023, 2023],
            "value": [1000.0, 50000.0],
        }
    )
    wide = pivot_indicators(ind)
    assert len(wide) == 1
    assert wide["gdp_per_capita_usd"].iloc[0] == 1000.0
    assert wide["population_total"].iloc[0] == 50000.0


def test_pivot_preserves_nulls():
    ind = pd.DataFrame(
        {
            "country_iso3": ["TST"],
            "indicator_name": ["gdp_per_capita_usd"],
            "year": [2023],
            "value": [np.nan],
        }
    )
    wide = pivot_indicators(ind)
    assert pd.isna(wide["gdp_per_capita_usd"].iloc[0])


# -- merge ------------------------------------------------------------------

def _city_dim() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "city_id": "testville",
                "city_name": "Testville",
                "city_name_zh": "测试城",
                "country_iso3": "TST",
                "timezone": "Asia/Shanghai",
                "is_capital": False,
                "grid_latitude": 39.89,
                "grid_longitude": 116.36,
                "grid_elevation_m": 47.0,
                "coordinate_snap_km": 4.2,
            }
        ]
    )


def _indicators() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "country_iso3": ["TST", "TST"],
            "indicator_id": ["NY.GDP.PCAP.CD", "SP.POP.TOTL"],
            "indicator_name": ["gdp_per_capita_usd", "population_total"],
            "indicator_label": ["GDP", "Pop"],
            "unit": ["USD", "persons"],
            "year": [2024, 2024],
            "value": [1000.0, 50000.0],
            "is_missing": [False, False],
            "out_of_plausible_range": [False, False],
            "obs_status": [None, None],
        }
    )


def test_merge_joins_indicators():
    annual = aggregate_annual(_daily(366))
    out = merge_annual(annual, _indicators(), _city_dim())
    assert len(out) == 1
    assert out["gdp_per_capita_usd"].iloc[0] == 1000.0
    assert out["population_total"].iloc[0] == 50000.0
    assert out["indicators_available"].iloc[0] == 2


def test_merge_keeps_weather_year_without_indicators():
    annual = aggregate_annual(_daily(366))
    ind = _indicators()
    ind["year"] = 2020  # no overlap with the 2024 weather year
    out = merge_annual(annual, ind, _city_dim())
    assert len(out) == 1
    assert out["indicators_available"].iloc[0] == 0
    assert pd.isna(out["gdp_per_capita_usd"].iloc[0])


def test_merge_attaches_city_metadata():
    annual = aggregate_annual(_daily(10))
    out = merge_annual(annual, _indicators(), _city_dim())
    assert out["city_name"].iloc[0] == "Testville"
    assert out["city_name_zh"].iloc[0] == "测试城"
    assert out["coordinate_snap_km"].iloc[0] == 4.2


def test_merge_front_columns_first():
    annual = aggregate_annual(_daily(10))
    out = merge_annual(annual, _indicators(), _city_dim())
    assert list(out.columns[:5]) == [
        "city_id", "city_name", "city_name_zh", "country_iso3", "year",
    ]


def test_merge_handles_unknown_city():
    # An annual row for a city absent from city_dim must not crash the join;
    # it simply carries null city metadata.
    annual = aggregate_annual(_daily(10))
    annual["city_id"] = "ghost_city"
    out = merge_annual(annual, _indicators(), _city_dim())
    assert len(out) == 1
    assert pd.isna(out["city_name"].iloc[0])
    assert pd.isna(out["country_iso3"].iloc[0])
