"""Aggregation and cross-source merge.

Produces the analysis-ready annual table that joins city-level weather with
country-level World Bank indicators. The join is a left join on
``(country_iso3, year)``; because the World Bank year range ends earlier than
the weather range, the most recent weather years simply carry null indicators.
That asymmetry is expected and documented, not a bug.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Base temperature for heating/cooling degree days.
HDD_CDD_BASE_C = 18.0
HOT_DAY_THRESHOLD_C = 30.0
FROST_DAY_THRESHOLD_C = 0.0


def aggregate_annual(weather: pd.DataFrame) -> pd.DataFrame:
    """Aggregate daily weather to one row per (city, year)."""
    w = weather.copy()

    tmean = w["temperature_2m_mean"]
    w["_hdd"] = np.where(
        tmean.notna() & (tmean < HDD_CDD_BASE_C), HDD_CDD_BASE_C - tmean, 0.0
    )
    w["_cdd"] = np.where(
        tmean.notna() & (tmean > HDD_CDD_BASE_C), tmean - HDD_CDD_BASE_C, 0.0
    )
    w["_hot_day"] = (w["temperature_2m_max"] >= HOT_DAY_THRESHOLD_C).astype(int)
    w["_frost_day"] = (w["temperature_2m_min"] < FROST_DAY_THRESHOLD_C).astype(int)
    w["_has_tmean"] = tmean.notna().astype(int)

    grp = w.groupby(["city_id", "year"], as_index=False).agg(
        days_observed=("date", "size"),
        days_with_temperature=("_has_tmean", "sum"),
        temp_mean_c=("temperature_2m_mean", "mean"),
        temp_max_c=("temperature_2m_max", "max"),
        temp_min_c=("temperature_2m_min", "min"),
        temp_range_mean_c=("temperature_range_c", "mean"),
        apparent_temp_mean_c=("apparent_temperature_mean", "mean"),
        precipitation_total_mm=("precipitation_sum", "sum"),
        rain_total_mm=("rain_sum", "sum"),
        snowfall_total_cm=("snowfall_sum", "sum"),
        precip_days=("is_precip_day", "sum"),
        snow_days=("is_snow_day", "sum"),
        sunshine_hours_total=("sunshine_hours", "sum"),
        daylight_hours_mean=("daylight_hours", "mean"),
        wind_speed_max_kmh=("wind_speed_10m_max", "max"),
        wind_gusts_max_kmh=("wind_gusts_10m_max", "max"),
        radiation_total_mj_m2=("shortwave_radiation_sum", "sum"),
        et0_total_mm=("et0_fao_evapotranspiration", "sum"),
        hot_days=("_hot_day", "sum"),
        frost_days=("_frost_day", "sum"),
        heating_degree_days=("_hdd", "sum"),
        cooling_degree_days=("_cdd", "sum"),
        qc_flagged_days=("qc_flag_count", lambda s: int((s > 0).sum())),
    )

    # Coverage against the actual number of days in that calendar year.
    grp["expected_days"] = np.where(
        (grp["year"] % 4 == 0) & ((grp["year"] % 100 != 0) | (grp["year"] % 400 == 0)),
        366,
        365,
    )
    grp["coverage_pct"] = (grp["days_observed"] / grp["expected_days"] * 100).round(2)

    for col in grp.select_dtypes(include=["float"]).columns:
        grp[col] = grp[col].round(3)

    return grp


def pivot_indicators(indicators: pd.DataFrame) -> pd.DataFrame:
    """Pivot the tidy indicator frame to one row per (country, year).

    Uses :meth:`DataFrame.pivot` rather than ``pivot_table`` on purpose:
    ``pivot_table`` defaults to ``dropna=True`` and would silently delete any
    indicator column whose values are entirely null, which is exactly the case
    that matters when an indicator stops being published.
    """
    wide = indicators.pivot(
        index=["country_iso3", "year"],
        columns="indicator_name",
        values="value",
    ).reset_index()
    wide.columns.name = None
    return wide


def merge_annual(
    annual: pd.DataFrame,
    indicators: pd.DataFrame,
    city_dim: pd.DataFrame,
) -> pd.DataFrame:
    """Join annual weather with country indicators and city metadata."""
    wide = pivot_indicators(indicators)

    meta_cols = [
        "city_id", "city_name", "city_name_zh", "country_iso3",
        "timezone", "is_capital", "grid_latitude", "grid_longitude",
        "grid_elevation_m", "coordinate_snap_km",
    ]
    out = annual.merge(city_dim[meta_cols], on="city_id", how="left")
    out = out.merge(wide, on=["country_iso3", "year"], how="left")

    # Year-level missingness signal for the indicator block.
    ind_cols = [c for c in wide.columns if c not in ("country_iso3", "year")]
    out["indicators_available"] = out[ind_cols].notna().sum(axis=1)

    front = ["city_id", "city_name", "city_name_zh", "country_iso3", "year"]
    rest = [c for c in out.columns if c not in front]
    return out[front + rest].sort_values(["city_id", "year"]).reset_index(drop=True)
