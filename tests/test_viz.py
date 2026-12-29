"""Tests for the dashboard generator."""

from __future__ import annotations

import json
import re

import pandas as pd
import pytest

from open_city_climate import viz


def _weather() -> pd.DataFrame:
    rows = []
    for city in ("a_city", "b_city"):
        for month in (1, 7):
            for day in (1, 2):
                rows.append(
                    {
                        "city_id": city,
                        "date": pd.Timestamp(2024, month, day),
                        "year": 2024,
                        "month": month,
                        "temperature_2m_mean": 10.0 if month == 1 else 28.0,
                        "temperature_2m_max": 14.0 if month == 1 else 33.0,
                        "temperature_2m_min": 5.0 if month == 1 else 22.0,
                        "precipitation_sum": 1.0,
                        "sunshine_hours": 6.0,
                        "qc_flags": "DST_OFFSET_MISMATCH" if city == "a_city" else "",
                        "qc_flag_count": 1 if city == "a_city" else 0,
                        "polar_condition": "normal",
                        "dst_offset_mismatch": city == "a_city",
                    }
                )
    return pd.DataFrame(rows)


def _annual() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "city_id": "a_city", "year": 2024, "coverage_pct": 100.0,
                "days_observed": 366, "temp_mean_c": 19.0, "temp_max_c": 33.0,
                "temp_min_c": 5.0, "precipitation_total_mm": 400.0,
                "sunshine_hours_total": 2100.0, "precip_days": 60, "snow_days": 0,
                "hot_days": 20, "frost_days": 10, "heating_degree_days": 800.0,
                "cooling_degree_days": 300.0, "wind_speed_max_kmh": 40.0,
                "qc_flagged_days": 1,
            },
            {
                "city_id": "b_city", "year": 2024, "coverage_pct": 100.0,
                "days_observed": 366, "temp_mean_c": 15.0, "temp_max_c": 30.0,
                "temp_min_c": 0.0, "precipitation_total_mm": 900.0,
                "sunshine_hours_total": 1800.0, "precip_days": 90, "snow_days": 5,
                "hot_days": 5, "frost_days": 30, "heating_degree_days": 1200.0,
                "cooling_degree_days": 100.0, "wind_speed_max_kmh": 55.0,
                "qc_flagged_days": 0,
            },
        ]
    )


def _city_dim() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "city_id": "a_city", "city_name": "A City", "city_name_zh": "甲城",
                "country_iso3": "AAA", "timezone": "Asia/Shanghai", "is_capital": True,
                "requested_latitude": 39.9, "requested_longitude": 116.4,
                "grid_latitude": 39.89, "grid_longitude": 116.36,
                "coordinate_snap_km": 4.2, "grid_elevation_m": 47.0,
                "utc_offset_seconds_api": 28800,
                "first_date": "2024-01-01", "last_date": "2024-12-31",
                "row_count": 366, "notes": "",
            },
            {
                "city_id": "b_city", "city_name": "B City", "city_name_zh": "乙城",
                "country_iso3": "BBB", "timezone": "Europe/Paris", "is_capital": False,
                "requested_latitude": 48.85, "requested_longitude": 2.35,
                "grid_latitude": 48.85, "grid_longitude": 2.35,
                "coordinate_snap_km": 0.0, "grid_elevation_m": 35.0,
                "utc_offset_seconds_api": 3600,
                "first_date": "2024-01-01", "last_date": "2024-12-31",
                "row_count": 366, "notes": "polar note",
            },
        ]
    )


def _country_dim() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"country_iso3": "AAA", "country_iso2": "AA", "country_name": "Alpha",
             "region": "East Asia", "income_level": "Upper middle income",
             "lending_type": "IBRD", "capital_city": "A City",
             "wb_longitude": 1.0, "wb_latitude": 2.0},
            {"country_iso3": "BBB", "country_iso2": "BB", "country_name": "Beta",
             "region": "Europe", "income_level": "High income",
             "lending_type": "LNX", "capital_city": "B City",
             "wb_longitude": 3.0, "wb_latitude": 4.0},
        ]
    )


def _indicators() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"country_iso3": "AAA", "indicator_id": "NY.GDP.PCAP.CD",
             "indicator_name": "gdp_per_capita_usd", "indicator_label": "GDP per capita",
             "unit": "USD", "year": 2024, "value": 12000.0, "is_missing": False,
             "out_of_plausible_range": False, "obs_status": None},
            {"country_iso3": "BBB", "indicator_id": "NY.GDP.PCAP.CD",
             "indicator_name": "gdp_per_capita_usd", "indicator_label": "GDP per capita",
             "unit": "USD", "year": 2024, "value": None, "is_missing": True,
             "out_of_plausible_range": False, "obs_status": None},
        ]
    )


@pytest.fixture
def payload():
    return viz.build_payload(
        weather=_weather(),
        annual=_annual(),
        city_dim=_city_dim(),
        country_dim=_country_dim(),
        indicators=_indicators(),
    )


# -- payload shape ----------------------------------------------------------

def test_payload_meta(payload):
    assert payload["meta"]["weather_rows"] == 8
    assert payload["meta"]["year_min"] == 2024
    assert payload["meta"]["year_max"] == 2024


def test_monthly_climatology(payload):
    rows = [r for r in payload["monthly"] if r["city_id"] == "a_city"]
    assert len(rows) == 2
    jan = next(r for r in rows if r["month"] == 1)
    jul = next(r for r in rows if r["month"] == 7)
    assert jan["temp_mean"] == 10.0
    assert jul["temp_mean"] == 28.0
    assert jan["days"] == 2


def test_monthly_sorted_by_month(payload):
    a = [r["month"] for r in payload["monthly"] if r["city_id"] == "a_city"]
    assert a == sorted(a)


def test_annual_records(payload):
    assert len(payload["annual"]) == 2
    rec = next(r for r in payload["annual"] if r["city_id"] == "a_city")
    assert rec["year"] == 2024
    assert rec["temp_mean_c"] == 19.0
    assert rec["hot_days"] == 20
    assert isinstance(rec["hot_days"], int)


def test_cities_include_country_metadata(payload):
    a = next(c for c in payload["cities"] if c["city_id"] == "a_city")
    assert a["name_zh"] == "甲城"
    assert a["country"]["income_level"] == "Upper middle income"


def test_qc_counts(payload):
    assert payload["qc"]["total_rows"] == 8
    assert payload["qc"]["flagged_rows"] == 4
    assert payload["qc"]["counts"]["DST_OFFSET_MISMATCH"] == 4


def test_qc_dst_by_city(payload):
    assert payload["qc"]["dst_by_city"] == {"a_city": 4}


def test_indicator_values(payload):
    vals = payload["indicators"]["values"]
    assert vals["AAA"]["2024"]["gdp_per_capita_usd"] == 12000.0
    # BBB is missing and must be absent rather than null.
    assert "BBB" not in vals


def test_indicator_missing_pct(payload):
    assert payload["indicators"]["missing_pct"]["gdp_per_capita_usd"] == 50.0


# -- embedding safety -------------------------------------------------------

def test_embed_escapes_script_close():
    blob = viz._embed({"x": "</script><script>alert(1)</script>"})
    assert "</script>" not in blob
    assert "<\\/script>" in blob


def test_embed_escapes_line_separators():
    blob = viz._embed({"x": "a\u2028b\u2029c"})
    assert "\u2028" not in blob
    assert "\u2029" not in blob


def test_embed_is_valid_json_after_unescape():
    blob = viz._embed({"a": 1, "b": "中文", "c": [1, 2, 3]})
    assert json.loads(blob.replace("<\\/", "</")) == {"a": 1, "b": "中文", "c": [1, 2, 3]}


# -- html output ------------------------------------------------------------

def test_write_dashboard_creates_file(tmp_path, payload, monkeypatch):
    class FakeCfg:
        docs_dir = tmp_path

    path = viz.write_dashboard(
        FakeCfg(), _weather(), _annual(), _city_dim(), _country_dim(), _indicators()
    )
    assert path.endswith("dashboard.html")
    text = (tmp_path / "dashboard.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in text
    assert "const DATA = {" in text


def test_dashboard_contains_no_external_resources(tmp_path):
    class FakeCfg:
        docs_dir = tmp_path

    viz.write_dashboard(
        FakeCfg(), _weather(), _annual(), _city_dim(), _country_dim(), _indicators()
    )
    text = (tmp_path / "dashboard.html").read_text(encoding="utf-8")
    assert "http://" not in text.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in text
    assert "<script src" not in text


def test_dashboard_has_no_map(tmp_path):
    """No map rendering: city coordinates would need map-compliance review."""
    class FakeCfg:
        docs_dir = tmp_path

    viz.write_dashboard(
        FakeCfg(), _weather(), _annual(), _city_dim(), _country_dim(), _indicators()
    )
    text = (tmp_path / "dashboard.html").read_text(encoding="utf-8").lower()
    for banned in ("leaflet", "mapbox", "openstreetmap", "geojson", "d3-geo"):
        assert banned not in text


def test_dashboard_embeds_city_names(tmp_path):
    class FakeCfg:
        docs_dir = tmp_path

    viz.write_dashboard(
        FakeCfg(), _weather(), _annual(), _city_dim(), _country_dim(), _indicators()
    )
    text = (tmp_path / "dashboard.html").read_text(encoding="utf-8")
    assert "甲城" in text
    assert "乙城" in text


def test_dashboard_embedded_json_parses(tmp_path):
    class FakeCfg:
        docs_dir = tmp_path

    viz.write_dashboard(
        FakeCfg(), _weather(), _annual(), _city_dim(), _country_dim(), _indicators()
    )
    text = (tmp_path / "dashboard.html").read_text(encoding="utf-8")
    m = re.search(r"const DATA = (\{.*?\});\n", text, re.S)
    assert m, "embedded DATA block not found"
    data = json.loads(m.group(1))
    assert data["meta"]["weather_rows"] == 8
    assert len(data["cities"]) == 2
