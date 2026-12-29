"""Tests for the weather cleaning layer."""

from __future__ import annotations

import pandas as pd
import pytest

from conftest import make_payload
from open_city_climate.clean_weather import (
    clean_weather,
    flatten_city,
    haversine_km,
    true_utc_offset_seconds,
)


def _raw(cities, payloads):
    return [{"city_id": c.id, "payload": p} for c, p in zip(cities, payloads)]


# -- helpers ----------------------------------------------------------------

def test_haversine_zero_distance():
    assert haversine_km(10.0, 20.0, 10.0, 20.0) == pytest.approx(0.0, abs=1e-9)


def test_haversine_known_distance():
    # Beijing -> Shanghai is roughly 1060 km.
    d = haversine_km(39.9042, 116.4074, 31.2304, 121.4737)
    assert 1000 < d < 1150


def test_true_offset_follows_dst():
    dates = pd.Series(pd.to_datetime(["2024-03-09", "2024-03-10", "2024-07-01"]))
    offs = true_utc_offset_seconds("America/New_York", dates)
    assert list(offs) == [-18000, -14400, -14400]


def test_true_offset_fixed_zone():
    dates = pd.Series(pd.to_datetime(["2024-01-15", "2024-07-15"]))
    offs = true_utc_offset_seconds("Asia/Shanghai", dates)
    assert list(offs) == [28800, 28800]


# -- flatten ----------------------------------------------------------------

def test_flatten_basic_shape(cities):
    p = make_payload(["2024-01-01", "2024-01-02"])
    df = flatten_city(cities[0], p)
    assert len(df) == 2
    assert df["city_id"].unique().tolist() == ["testville"]
    assert df["temperature_2m_max"].tolist() == [10.0, 10.0]
    assert pd.api.types.is_datetime64_any_dtype(df["date"])


def test_flatten_handles_missing_variable(cities):
    p = make_payload(["2024-01-01"])
    del p["daily"]["wind_gusts_10m_max"]
    df = flatten_city(cities[0], p)
    assert df["wind_gusts_10m_max"].isna().all()


def test_flatten_empty_daily(cities):
    p = make_payload(["2024-01-01"])
    p["daily"] = {"time": []}
    assert flatten_city(cities[0], p).empty


# -- primary key ------------------------------------------------------------

def test_duplicate_rows_are_dropped(cities, cfg):
    p = make_payload(["2024-01-01", "2024-01-01", "2024-01-02"])
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert len(weather) == 2
    assert not weather.duplicated(subset=["city_id", "date"]).any()
    assert weather.attrs["duplicates_removed"] == 1


# -- sentinel / polar -------------------------------------------------------

def test_polar_sentinel_is_nulled_and_flagged(cities, cfg):
    p = make_payload(
        ["2024-12-01", "2024-12-02"],
        timezone="Arctic/Longyearbyen",
        utc_offset=3600,
        overrides={
            "sunrise": ["2024-12-01T00:00", "2024-12-02T00:00"],
            "sunset": ["2024-12-01T00:00", "2024-12-02T00:00"],
            "daylight_duration": [0.0, 0.0],
        },
    )
    weather, _ = clean_weather(_raw([cities[1]], [p]), cfg)
    assert weather["sunrise_local"].isna().all()
    assert weather["sunset_local"].isna().all()
    assert (weather["polar_condition"] == "polar_night").all()
    assert weather["qc_flags"].str.contains("SUNRISE_SUNSET_SENTINEL").all()


def test_midnight_sun_classified(cities, cfg):
    p = make_payload(
        ["2024-06-01"],
        timezone="Arctic/Longyearbyen",
        overrides={"daylight_duration": [86400.0], "sunshine_duration": [86400.0]},
    )
    weather, _ = clean_weather(_raw([cities[1]], [p]), cfg)
    assert weather["polar_condition"].iloc[0] == "midnight_sun"


def test_normal_sunrise_preserved(cities, cfg):
    p = make_payload(["2024-06-01"])
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert weather["sunrise_local"].iloc[0] == "06:30"
    assert weather["sunset_local"].iloc[0] == "18:30"
    assert weather["polar_condition"].iloc[0] == "normal"


# -- DST --------------------------------------------------------------------

def test_dst_mismatch_flagged(cities, cfg):
    # API reports a fixed EST offset; July is really EDT.
    p = make_payload(
        ["2024-07-01"],
        utc_offset=-18000,
        timezone="America/New_York",
    )
    weather, dim = clean_weather(_raw([cities[2]], [p]), cfg)
    row = weather.iloc[0]
    assert row["utc_offset_seconds_true"] == -14400
    assert bool(row["dst_offset_mismatch"]) is True
    assert "DST_OFFSET_MISMATCH" in row["qc_flags"]
    # The API's fixed offset is a city-level attribute and lives in city_dim.
    assert dim["utc_offset_seconds_api"].iloc[0] == -18000


def test_no_dst_mismatch_for_fixed_zone(cities, cfg):
    p = make_payload(["2024-07-01"])
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert not weather["dst_offset_mismatch"].any()


# -- physical bounds and invariants ----------------------------------------

def test_out_of_range_temperature_flagged(cities, cfg):
    p = make_payload(["2024-01-01"], overrides={"temperature_2m_max": [999.0]})
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "TEMPERATURE_2M_MAX_OUT_OF_RANGE" in weather["qc_flags"].iloc[0]
    # Value is flagged, never clipped.
    assert weather["temperature_2m_max"].iloc[0] == 999.0


def test_inverted_temperature_flagged(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={"temperature_2m_max": [1.0], "temperature_2m_min": [5.0]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "TEMP_MAX_BELOW_MIN" in weather["qc_flags"].iloc[0]


def test_mean_outside_minmax_flagged(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={
            "temperature_2m_max": [10.0],
            "temperature_2m_min": [2.0],
            "temperature_2m_mean": [30.0],
        },
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "TEMP_MEAN_OUTSIDE_MINMAX" in weather["qc_flags"].iloc[0]


def test_sunshine_exceeding_daylight_flagged(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={"sunshine_duration": [50000.0], "daylight_duration": [40000.0]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "SUNSHINE_EXCEEDS_DAYLIGHT" in weather["qc_flags"].iloc[0]


def test_gust_below_wind_flagged(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={"wind_speed_10m_max": [30.0], "wind_gusts_10m_max": [10.0]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "GUST_BELOW_WIND_SPEED" in weather["qc_flags"].iloc[0]


def test_unknown_weather_code_flagged(cities, cfg):
    p = make_payload(["2024-01-01"], overrides={"weather_code": [123]})
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert "WEATHER_CODE_UNKNOWN" in weather["qc_flags"].iloc[0]
    assert weather["weather_description"].isna().all()


def test_clean_row_has_no_flags(cities, cfg):
    p = make_payload(["2024-01-01"])
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert weather["qc_flags"].iloc[0] == ""
    assert weather["qc_flag_count"].iloc[0] == 0


def test_multiple_flags_joined(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={"temperature_2m_max": [999.0], "wind_speed_10m_max": [-5.0]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    flags = weather["qc_flags"].iloc[0].split(";")
    assert "TEMPERATURE_2M_MAX_OUT_OF_RANGE" in flags
    assert "WIND_SPEED_10M_MAX_OUT_OF_RANGE" in flags
    assert weather["qc_flag_count"].iloc[0] == len(flags)


# -- derived columns --------------------------------------------------------

def test_derived_columns(cities, cfg):
    p = make_payload(["2024-01-01"])
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    row = weather.iloc[0]
    assert row["temperature_range_c"] == pytest.approx(8.0)
    assert row["sunshine_hours"] == pytest.approx(8.0)
    assert row["daylight_hours"] == pytest.approx(12.0)
    assert row["sunshine_pct_of_daylight"] == pytest.approx(66.667, abs=1e-2)
    assert row["wind_speed_max_ms"] == pytest.approx(12.0 / 3.6)
    assert row["wind_dir_cardinal"] == "S"
    assert row["weather_description"] == "Mainly clear"
    assert row["weather_group"] == "clear"
    assert row["is_precip_day"] is False or row["is_precip_day"] == False  # noqa: E712


def test_cardinal_boundaries(cities, cfg):
    p = make_payload(
        ["2024-01-01", "2024-01-02", "2024-01-03"],
        overrides={"wind_direction_10m_dominant": [0, 180, 350]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert weather["wind_dir_cardinal"].tolist() == ["N", "S", "N"]


def test_sunshine_pct_nan_when_no_daylight(cities, cfg):
    p = make_payload(["2024-01-01"], overrides={"daylight_duration": [0.0]})
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert pd.isna(weather["sunshine_pct_of_daylight"].iloc[0])


def test_precip_and_snow_day_flags(cities, cfg):
    p = make_payload(
        ["2024-01-01"],
        overrides={"precipitation_sum": [5.0], "snowfall_sum": [2.0], "rain_sum": [3.0]},
    )
    weather, _ = clean_weather(_raw([cities[0]], [p]), cfg)
    assert bool(weather["is_precip_day"].iloc[0]) is True
    assert bool(weather["is_snow_day"].iloc[0]) is True


# -- city dimension ---------------------------------------------------------

def test_city_dim_reports_snap_distance(cities, cfg):
    p = make_payload(["2024-01-01"], lat=39.89455, lon=116.35983)
    _, dim = clean_weather(_raw([cities[0]], [p]), cfg)
    row = dim.iloc[0]
    assert row["city_id"] == "testville"
    assert row["requested_latitude"] == 39.9042
    assert row["grid_latitude"] == 39.89455
    assert 0 < row["coordinate_snap_km"] < 10


def test_city_dim_row_count(cities, cfg):
    p = make_payload(["2024-01-01", "2024-01-02", "2024-01-03"])
    _, dim = clean_weather(_raw([cities[0]], [p]), cfg)
    assert dim["row_count"].iloc[0] == 3
    assert str(dim["first_date"].iloc[0]) == "2024-01-01"
    assert str(dim["last_date"].iloc[0]) == "2024-01-03"


def test_empty_input_raises(cfg):
    with pytest.raises(RuntimeError):
        clean_weather([], cfg)
