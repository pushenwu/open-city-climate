"""Weather cleaning: raw Open-Meteo payloads -> tidy, validated daily frame.

The raw API payload for one city looks like::

    {"latitude": 39.89455, "longitude": 116.35983, "elevation": 47.0,
     "utc_offset_seconds": 28800, "timezone": "Asia/Shanghai",
     "daily_units": {...},
     "daily": {"time": ["2024-01-01", ...], "temperature_2m_max": [0.7, ...], ...}}

Cleaning steps
--------------
1. Flatten the nested ``daily`` block into one row per (city, local date).
2. Coerce types and enforce a unique ``(city_id, date)`` primary key.
3. Recompute the true UTC offset per row. The API reports a single **fixed**
   offset for the whole range and ignores DST, so for cities like New York the
   reported offset is wrong for part of the year. Rows where the two disagree
   are flagged, never silently corrected.
4. Detect sentinel ``sunrise``/``sunset`` values (``T00:00``) emitted during
   polar night and midnight sun, and null them out.
5. Validate every measurement against physical bounds and cross-field
   invariants (tmax >= tmin, sunshine <= daylight, ...).
6. Add derived columns in analysis-friendly units.

Nothing is dropped or clipped. Every anomaly becomes a code in ``qc_flags`` so
downstream users can decide what to do with it.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .config import City, Config
from .wmo import WMO_CODES, WMO_GROUP

# Physical plausibility bounds. These are deliberately wide -- they catch unit
# errors and corrupted payloads, not genuine extremes.
BOUNDS: dict[str, tuple[float, float]] = {
    "temperature_2m_max": (-90.0, 60.0),
    "temperature_2m_min": (-90.0, 60.0),
    "temperature_2m_mean": (-90.0, 60.0),
    "apparent_temperature_max": (-110.0, 70.0),
    "apparent_temperature_min": (-110.0, 70.0),
    "apparent_temperature_mean": (-110.0, 70.0),
    "precipitation_sum": (0.0, 2000.0),
    "rain_sum": (0.0, 2000.0),
    "snowfall_sum": (0.0, 500.0),
    "precipitation_hours": (0.0, 24.0),
    "sunshine_duration": (0.0, 86400.0),
    "daylight_duration": (0.0, 86400.0),
    "wind_speed_10m_max": (0.0, 450.0),
    "wind_gusts_10m_max": (0.0, 500.0),
    "wind_direction_10m_dominant": (0.0, 360.0),
    "shortwave_radiation_sum": (0.0, 45.0),
    "et0_fao_evapotranspiration": (0.0, 25.0),
}

# Tolerance for cross-field comparisons, absorbing rounding in the API output.
EPS = 1e-6

NUMERIC_COLS = list(BOUNDS.keys())
# Codes are numeric but carry no bounds; validated against the WMO table instead.
CODE_COLS = ["weather_code"]
# Extra numeric columns without bounds, extracted alongside NUMERIC_COLS.
EXTRACT_COLS = NUMERIC_COLS + CODE_COLS
STRING_TIME_COLS = ["sunrise", "sunset"]

CARDINALS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def true_utc_offset_seconds(tz_name: str, dates: pd.Series) -> np.ndarray:
    """UTC offset in seconds for each local date, honouring DST.

    Evaluated at local noon to avoid ambiguity around DST transition hours.
    """
    zi = ZoneInfo(tz_name)
    cache: dict[Any, int] = {}
    out = np.empty(len(dates), dtype=np.int64)
    for i, d in enumerate(dates):
        key = d.toordinal()
        off = cache.get(key)
        if off is None:
            dt = datetime(d.year, d.month, d.day, 12, 0, tzinfo=zi)
            off = int(dt.utcoffset().total_seconds())  # type: ignore[union-attr]
            cache[key] = off
        out[i] = off
    return out


def _cardinal(deg: float) -> str | None:
    if pd.isna(deg):
        return None
    return CARDINALS[int((float(deg) + 11.25) // 22.5) % 16]


def _build_flags(n_rows: int, checks: list[tuple[pd.Series, str]]) -> pd.Series:
    """Combine boolean masks into a semicolon-separated flag string."""
    if not checks:
        return pd.Series([""] * n_rows, dtype="object")
    mat = np.column_stack([m.to_numpy(dtype=bool) for m, _ in checks])
    codes = [c for _, c in checks]
    out = np.full(n_rows, "", dtype=object)
    rows, cols = np.nonzero(mat)
    for i, j in zip(rows.tolist(), cols.tolist()):
        out[i] = f"{out[i]};{codes[j]}" if out[i] else codes[j]
    return pd.Series(out, dtype="object")


# --------------------------------------------------------------------------
# flatten
# --------------------------------------------------------------------------

def flatten_city(city: City, payload: dict[str, Any]) -> pd.DataFrame:
    """Turn one city's nested ``daily`` block into a tidy frame."""
    daily = payload.get("daily") or {}
    times = daily.get("time") or []
    if not times:
        return pd.DataFrame()

    data: dict[str, Any] = {"city_id": city.id, "date": pd.to_datetime(times)}

    for col in EXTRACT_COLS:
        vals = daily.get(col)
        data[col] = vals if vals is not None else [None] * len(times)
    for col in STRING_TIME_COLS:
        vals = daily.get(col)
        data[col] = vals if vals is not None else [None] * len(times)

    df = pd.DataFrame(data)
    for col in EXTRACT_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["grid_latitude"] = payload.get("latitude")
    df["grid_longitude"] = payload.get("longitude")
    df["grid_elevation_m"] = payload.get("elevation")
    df["utc_offset_seconds_api"] = payload.get("utc_offset_seconds")
    df["timezone"] = payload.get("timezone") or city.timezone
    return df


# --------------------------------------------------------------------------
# clean
# --------------------------------------------------------------------------

def clean_weather(
    raw: list[dict[str, Any]],
    cfg: Config,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean the raw weather payloads.

    Returns ``(weather_daily, city_dim)``.
    """
    by_id = {c.id: c for c in cfg.cities}

    frames = [flatten_city(by_id[r["city_id"]], r["payload"]) for r in raw]
    frames = [f for f in frames if not f.empty]
    if not frames:
        raise RuntimeError("no weather rows were produced from the raw payloads")

    df = pd.concat(frames, ignore_index=True)

    # -- primary key -------------------------------------------------------
    before = len(df)
    df = df.sort_values(["city_id", "date"], kind="stable")
    df = df.drop_duplicates(subset=["city_id", "date"], keep="first").reset_index(drop=True)
    dupes_removed = before - len(df)

    df["date"] = pd.to_datetime(df["date"]).dt.normalize()

    # -- sentinel sunrise / sunset ----------------------------------------
    sunrise_raw = df["sunrise"].astype("string")
    sunset_raw = df["sunset"].astype("string")
    sun_sentinel = sunrise_raw.str.endswith("T00:00", na=False) & sunset_raw.str.endswith(
        "T00:00", na=False
    )

    def _hhmm(series: pd.Series) -> pd.Series:
        return series.astype("string").str.slice(11, 16).astype("object")

    df["sunrise_local"] = _hhmm(sunrise_raw)
    df["sunset_local"] = _hhmm(sunset_raw)
    df.loc[sun_sentinel, ["sunrise_local", "sunset_local"]] = None

    # Polar classification from daylight duration.
    daylight = df["daylight_duration"]
    df["polar_condition"] = np.select(
        [daylight <= 0, daylight >= 86400 - EPS],
        ["polar_night", "midnight_sun"],
        default="normal",
    )
    df.loc[daylight.isna(), "polar_condition"] = None

    # -- true UTC offset vs the API's fixed offset ------------------------
    tz_by_city = {c.id: c.timezone for c in cfg.cities}
    df["utc_offset_seconds_true"] = 0
    for cid, grp in df.groupby("city_id", sort=False):
        tz = tz_by_city.get(cid) or grp["timezone"].iloc[0]
        df.loc[grp.index, "utc_offset_seconds_true"] = true_utc_offset_seconds(tz, grp["date"])

    df["dst_offset_mismatch"] = (
        df["utc_offset_seconds_api"].notna()
        & (df["utc_offset_seconds_api"] != df["utc_offset_seconds_true"])
    )

    # -- QC checks ---------------------------------------------------------
    checks: list[tuple[pd.Series, str]] = []

    for col, (lo, hi) in BOUNDS.items():
        v = df[col]
        checks.append((v.notna() & ((v < lo - EPS) | (v > hi + EPS)), f"{col.upper()}_OUT_OF_RANGE"))

    checks.append((sun_sentinel, "SUNRISE_SUNSET_SENTINEL"))
    checks.append((df["dst_offset_mismatch"], "DST_OFFSET_MISMATCH"))

    checks.append(
        (
            df["temperature_2m_max"].notna()
            & df["temperature_2m_min"].notna()
            & (df["temperature_2m_max"] < df["temperature_2m_min"] - EPS),
            "TEMP_MAX_BELOW_MIN",
        )
    )
    checks.append(
        (
            df["temperature_2m_mean"].notna()
            & df["temperature_2m_max"].notna()
            & df["temperature_2m_min"].notna()
            & (
                (df["temperature_2m_mean"] > df["temperature_2m_max"] + 0.05)
                | (df["temperature_2m_mean"] < df["temperature_2m_min"] - 0.05)
            ),
            "TEMP_MEAN_OUTSIDE_MINMAX",
        )
    )
    checks.append(
        (
            df["sunshine_duration"].notna()
            & df["daylight_duration"].notna()
            & (df["sunshine_duration"] > df["daylight_duration"] + 1.0),
            "SUNSHINE_EXCEEDS_DAYLIGHT",
        )
    )
    checks.append(
        (
            df["rain_sum"].notna()
            & df["precipitation_sum"].notna()
            & (df["rain_sum"] > df["precipitation_sum"] + 0.01),
            "RAIN_EXCEEDS_PRECIPITATION",
        )
    )
    checks.append(
        (
            df["wind_gusts_10m_max"].notna()
            & df["wind_speed_10m_max"].notna()
            & (df["wind_gusts_10m_max"] < df["wind_speed_10m_max"] - 0.01),
            "GUST_BELOW_WIND_SPEED",
        )
    )
    checks.append(
        (
            df["precipitation_hours"].notna()
            & (df["precipitation_hours"] <= 0)
            & df["precipitation_sum"].notna()
            & (df["precipitation_sum"] > 0.5),
            "PRECIP_HOURS_ZERO_WITH_RAIN",
        )
    )
    checks.append(
        (
            df["weather_code"].notna() & ~df["weather_code"].isin(list(WMO_CODES.keys())),
            "WEATHER_CODE_UNKNOWN",
        )
    )

    df["qc_flags"] = _build_flags(len(df), checks)
    df["qc_flag_count"] = df["qc_flags"].str.count(";") + df["qc_flags"].ne("").astype(int)

    # -- derived columns ---------------------------------------------------
    df["temperature_range_c"] = df["temperature_2m_max"] - df["temperature_2m_min"]
    df["sunshine_hours"] = df["sunshine_duration"] / 3600.0
    df["daylight_hours"] = df["daylight_duration"] / 3600.0
    df["sunshine_pct_of_daylight"] = np.where(
        df["daylight_duration"] > 0,
        df["sunshine_duration"] / df["daylight_duration"] * 100.0,
        np.nan,
    )
    df["wind_speed_max_ms"] = df["wind_speed_10m_max"] / 3.6
    df["wind_gusts_max_ms"] = df["wind_gusts_10m_max"] / 3.6
    df["is_precip_day"] = df["precipitation_sum"].fillna(0) >= 0.1
    df["is_snow_day"] = df["snowfall_sum"].fillna(0) > 0
    df["wind_dir_cardinal"] = df["wind_direction_10m_dominant"].map(_cardinal)

    code = df["weather_code"]
    df["weather_description"] = code.map(
        lambda v: WMO_CODES.get(int(v)) if pd.notna(v) else None
    )
    df["weather_group"] = code.map(
        lambda v: WMO_GROUP.get(int(v)) if pd.notna(v) else None
    )

    dt = df["date"].dt
    df["year"] = dt.year
    df["month"] = dt.month
    df["day"] = dt.day
    df["day_of_year"] = dt.day_of_year
    df["iso_week"] = dt.isocalendar().week.astype("int64")
    df["quarter"] = dt.quarter
    df["is_weekend"] = dt.day_of_week >= 5

    # -- column order ------------------------------------------------------
    # City-level attributes (timezone, grid coordinates, the API's fixed UTC
    # offset) live in city_dim. Repeating them across every daily row would
    # bloat the file by ~20% and break normalisation.
    ordered = [
        "city_id", "date", "year", "month", "day", "quarter",
        "day_of_year", "iso_week", "is_weekend",
        "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
        "temperature_range_c",
        "apparent_temperature_max", "apparent_temperature_min", "apparent_temperature_mean",
        "precipitation_sum", "rain_sum", "snowfall_sum", "precipitation_hours",
        "is_precip_day", "is_snow_day",
        "sunshine_duration", "daylight_duration", "sunshine_hours", "daylight_hours",
        "sunshine_pct_of_daylight",
        "sunrise_local", "sunset_local", "polar_condition",
        "wind_speed_10m_max", "wind_gusts_10m_max", "wind_direction_10m_dominant",
        "wind_dir_cardinal", "wind_speed_max_ms", "wind_gusts_max_ms",
        "shortwave_radiation_sum", "et0_fao_evapotranspiration",
        "weather_code", "weather_description", "weather_group",
        "utc_offset_seconds_true", "dst_offset_mismatch",
        "qc_flags", "qc_flag_count",
    ]

    # -- city dimension ----------------------------------------------------
    dim_rows = []
    for city in cfg.cities:
        sub = df[df["city_id"] == city.id]
        if sub.empty:
            continue
        glat = float(sub["grid_latitude"].iloc[0])
        glon = float(sub["grid_longitude"].iloc[0])
        dim_rows.append(
            {
                "city_id": city.id,
                "city_name": city.name,
                "city_name_zh": city.name_zh,
                "country_iso3": city.country_iso3,
                "timezone": city.timezone,
                "is_capital": city.is_capital,
                "requested_latitude": city.latitude,
                "requested_longitude": city.longitude,
                "grid_latitude": glat,
                "grid_longitude": glon,
                "coordinate_snap_km": round(haversine_km(city.latitude, city.longitude, glat, glon), 3),
                "grid_elevation_m": float(sub["grid_elevation_m"].iloc[0]),
                "utc_offset_seconds_api": int(sub["utc_offset_seconds_api"].iloc[0]),
                "first_date": sub["date"].min().date(),
                "last_date": sub["date"].max().date(),
                "row_count": len(sub),
                "notes": city.notes,
            }
        )
    city_dim = pd.DataFrame(dim_rows)

    df = df[ordered]
    df.attrs["duplicates_removed"] = dupes_removed
    return df, city_dim
