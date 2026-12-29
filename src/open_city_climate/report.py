"""Markdown report generation: data dictionary and data quality report."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

from .config import Config
from .quality import CheckResult

# Column descriptions. Anything not listed here falls back to a generic note,
# which the report generator surfaces so the dictionary never silently drifts.
COLUMN_DOCS: dict[str, str] = {
    # keys / dimensions
    "city_id": "Stable slug identifier for the city (primary key component).",
    "date": "Local calendar date (ISO 8601) as defined by the city's IANA timezone.",
    "year": "Calendar year of `date`.",
    "month": "Calendar month of `date` (1-12).",
    "day": "Day of month of `date` (1-31).",
    "quarter": "Calendar quarter of `date` (1-4).",
    "day_of_year": "Ordinal day within the year (1-366).",
    "iso_week": "ISO-8601 week number.",
    "is_weekend": "True when `date` falls on Saturday or Sunday.",
    "city_name": "English city name.",
    "city_name_zh": "Chinese city name.",
    "country_iso3": "ISO 3166-1 alpha-3 country code.",
    "country_iso2": "ISO 3166-1 alpha-2 country code.",
    "country_name": "Country name as published by the World Bank.",
    "timezone": "IANA timezone used to define the local day.",
    "is_capital": "True when the city is the national capital.",
    # temperature
    "temperature_2m_max": "Daily maximum 2 m air temperature (degC).",
    "temperature_2m_min": "Daily minimum 2 m air temperature (degC).",
    "temperature_2m_mean": "Daily mean 2 m air temperature (degC).",
    "temperature_range_c": "Derived: `temperature_2m_max - temperature_2m_min` (degC).",
    "apparent_temperature_max": "Daily maximum apparent (feels-like) temperature (degC).",
    "apparent_temperature_min": "Daily minimum apparent (feels-like) temperature (degC).",
    "apparent_temperature_mean": "Daily mean apparent (feels-like) temperature (degC).",
    # precipitation
    "precipitation_sum": "Total precipitation, rain + snow (mm).",
    "rain_sum": "Rainfall only (mm).",
    "snowfall_sum": "Snowfall depth (cm) -- note the unit differs from rain.",
    "precipitation_hours": "Hours during the day with precipitation (h).",
    "is_precip_day": "True when `precipitation_sum >= 0.1 mm`.",
    "is_snow_day": "True when `snowfall_sum > 0`.",
    # sun
    "sunshine_duration": "Seconds of bright sunshine (direct irradiance > 120 W/m2).",
    "daylight_duration": "Seconds between sunrise and sunset.",
    "sunshine_hours": "Derived: `sunshine_duration / 3600` (h).",
    "daylight_hours": "Derived: `daylight_duration / 3600` (h).",
    "sunshine_pct_of_daylight": "Derived: sunshine as a percentage of daylight (%).",
    "sunrise_local": "Local sunrise time as HH:MM. Null when the API returned a polar sentinel.",
    "sunset_local": "Local sunset time as HH:MM. Null when the API returned a polar sentinel.",
    "polar_condition": "`polar_night`, `midnight_sun` or `normal`, derived from daylight duration.",
    # wind
    "wind_speed_10m_max": "Daily maximum 10 m wind speed (km/h).",
    "wind_gusts_10m_max": "Daily maximum 10 m wind gust (km/h).",
    "wind_direction_10m_dominant": "Dominant wind direction (degrees, 0 = north).",
    "wind_dir_cardinal": "Derived 16-point compass label for the dominant direction.",
    "wind_speed_max_ms": "Derived: `wind_speed_10m_max / 3.6` (m/s).",
    "wind_gusts_max_ms": "Derived: `wind_gusts_10m_max / 3.6` (m/s).",
    # radiation / et
    "shortwave_radiation_sum": "Daily shortwave radiation total (MJ/m2).",
    "et0_fao_evapotranspiration": "FAO-56 Penman-Monteith reference evapotranspiration (mm).",
    # weather code
    "weather_code": "WMO 4677 weather interpretation code.",
    "weather_description": "Human-readable label for `weather_code`.",
    "weather_group": "Coarse grouping of `weather_code` (clear/cloudy/fog/rain/snow/...).",
    # offsets / grid
    "utc_offset_seconds_api": "UTC offset reported by the API. Fixed for the whole range; ignores DST.",
    "utc_offset_seconds_true": "UTC offset recomputed from the IANA timezone for this specific date.",
    "dst_offset_mismatch": "True when the API offset differs from the true offset (DST artefact).",
    "grid_latitude": "Latitude of the ERA5 grid cell actually sampled (snapped from the request).",
    "grid_longitude": "Longitude of the ERA5 grid cell actually sampled (snapped from the request).",
    "grid_elevation_m": "Elevation of the sampled grid cell from a 90 m DEM (m).",
    "requested_latitude": "City-centre latitude supplied in config/cities.yaml.",
    "requested_longitude": "City-centre longitude supplied in config/cities.yaml.",
    "coordinate_snap_km": "Great-circle distance between requested and sampled coordinates (km).",
    # qc
    "qc_flags": "Semicolon-separated QC flag codes. Empty string means the row is clean.",
    "qc_flag_count": "Number of QC flags on the row.",
    # annual aggregates
    "days_observed": "Number of daily rows present for this city-year.",
    "days_with_temperature": "Number of days with a non-null mean temperature.",
    "expected_days": "Days in the calendar year (365 or 366).",
    "coverage_pct": "`days_observed / expected_days * 100`.",
    "temp_mean_c": "Annual mean of daily mean temperature (degC).",
    "temp_max_c": "Annual maximum of daily maximum temperature (degC).",
    "temp_min_c": "Annual minimum of daily minimum temperature (degC).",
    "temp_range_mean_c": "Annual mean of the daily temperature range (degC).",
    "apparent_temp_mean_c": "Annual mean apparent temperature (degC).",
    "precipitation_total_mm": "Annual total precipitation (mm).",
    "rain_total_mm": "Annual total rainfall (mm).",
    "snowfall_total_cm": "Annual total snowfall depth (cm).",
    "precip_days": "Days with precipitation >= 0.1 mm.",
    "snow_days": "Days with snowfall.",
    "sunshine_hours_total": "Annual total bright sunshine (h).",
    "daylight_hours_mean": "Annual mean daylight length (h).",
    "wind_speed_max_kmh": "Annual maximum wind speed (km/h).",
    "wind_gusts_max_kmh": "Annual maximum wind gust (km/h).",
    "radiation_total_mj_m2": "Annual total shortwave radiation (MJ/m2).",
    "et0_total_mm": "Annual total reference evapotranspiration (mm).",
    "hot_days": "Days with maximum temperature >= 30 degC.",
    "frost_days": "Days with minimum temperature < 0 degC.",
    "heating_degree_days": "Heating degree days, base 18 degC.",
    "cooling_degree_days": "Cooling degree days, base 18 degC.",
    "qc_flagged_days": "Days carrying at least one QC flag.",
    "indicators_available": "Count of non-null country indicators joined to this city-year.",
    # indicators
    "indicator_id": "World Bank indicator code (primary key component).",
    "indicator_name": "Snake-case short name for the indicator.",
    "indicator_label": "Human-readable indicator label.",
    "unit": "Unit of measurement.",
    "value": "Indicator value. Null when the World Bank has no observation.",
    "is_missing": "True when `value` is null.",
    "out_of_plausible_range": "True when `value` falls outside the configured plausible range.",
    "obs_status": "World Bank observation status code, when present.",
    # country dim
    "region": "World Bank region.",
    "income_level": "World Bank income group.",
    "lending_type": "World Bank lending category.",
    "capital_city": "Capital city name per the World Bank.",
    "wb_longitude": "Country centroid longitude per the World Bank.",
    "wb_latitude": "Country centroid latitude per the World Bank.",
    "first_date": "First date present for this city in the dataset.",
    "last_date": "Last date present for this city in the dataset.",
    "row_count": "Number of daily rows for this city.",
    "notes": "Free-text caveat for this record.",
}

# Logical table name -> published filename. The daily table is ~180k rows and
# is written gzip-compressed; pandas and most tools read .csv.gz transparently.
OUTPUT_FILENAMES: dict[str, str] = {
    "weather_daily": "weather_daily.csv.gz",
    "city_dim": "city_dim.csv",
    "country_indicators": "country_indicators.csv",
    "country_dim": "country_dim.csv",
    "city_climate_annual": "city_climate_annual.csv",
}

TABLE_DOCS: dict[str, str] = {
    "weather_daily": (
        "Daily weather observations, one row per (city_id, date). Primary key: "
        "`city_id` + `date`. Every anomaly is recorded in `qc_flags`; no row is "
        "dropped or clipped."
    ),
    "city_dim": "City dimension table with requested vs. sampled coordinates.",
    "country_indicators": (
        "Tidy long table of World Bank country indicators. Primary key: "
        "`country_iso3` + `indicator_id` + `year`. The full grid is materialised, "
        "so a missing observation is an explicit null row rather than an absent row."
    ),
    "country_dim": "Country dimension table from the World Bank country endpoint.",
    "city_climate_annual": (
        "Analysis-ready annual table joining city-level weather aggregates with "
        "country-level indicators. Join key: `country_iso3` + `year`."
    ),
}


def column_docs(cfg: Config) -> dict[str, str]:
    """Column descriptions, including config-driven indicator columns.

    Pivoted indicator columns appear in ``city_climate_annual`` under their
    snake-case names, which come from ``config/indicators.yaml``. Deriving
    their descriptions from the config keeps the dictionary in sync instead of
    letting it drift.
    """
    docs = dict(COLUMN_DOCS)
    for ind in cfg.indicators:
        docs[ind.name] = (
            f"{ind.label} ({ind.unit}). Joined from World Bank indicator "
            f"`{ind.id}` at country-year level."
        )
    return docs


def _fmt_pct(v: float) -> str:
    return f"{v:.2f}%"


def write_data_dictionary(cfg: Config, outputs: dict[str, pd.DataFrame]) -> None:
    cfg.docs_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.docs_dir / "DATA_DICTIONARY.md"
    docs = column_docs(cfg)

    lines: list[str] = [
        "# Data Dictionary",
        "",
        f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
        f"`python -m open_city_climate.cli`.",
        "",
        "All files live in `data/processed/`, UTF-8 encoded with a header row.",
        "Missing values are written as empty fields. `weather_daily.csv.gz` is "
        "gzip-compressed and reads transparently with `pandas.read_csv`.",
        "",
    ]

    for name, df in outputs.items():
        filename = OUTPUT_FILENAMES.get(name, f"{name}.csv")
        lines += [
            f"## `{filename}`",
            "",
            TABLE_DOCS.get(name, ""),
            "",
            f"**{len(df):,} rows x {len(df.columns)} columns**",
            "",
            "| Column | Type | Null % | Description |",
            "| --- | --- | ---: | --- |",
        ]
        for col in df.columns:
            dtype = str(df[col].dtype)
            null_pct = _fmt_pct(df[col].isna().mean() * 100)
            doc = docs.get(col, "_undocumented_")
            lines.append(f"| `{col}` | `{dtype}` | {null_pct} | {doc} |")
        lines.append("")

        undocumented = [c for c in df.columns if c not in docs]
        if undocumented:
            lines += [
                f"> Note: {len(undocumented)} column(s) lack a curated description: "
                + ", ".join(f"`{c}`" for c in undocumented),
                "",
            ]

    path.write_text("\n".join(lines), encoding="utf-8")


def write_quality_report(
    cfg: Config,
    results: list[CheckResult],
    run_meta: dict[str, Any],
    weather: pd.DataFrame,
    indicators: pd.DataFrame,
) -> None:
    cfg.docs_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.docs_dir / "QUALITY_REPORT.md"

    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1

    lines: list[str] = [
        "# Data Quality Report",
        "",
        f"Generated {run_meta['generated_at']} by pipeline version "
        f"`{run_meta['pipeline_version']}`.",
        "",
        "## Run summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Weather rows | {run_meta['weather_rows']:,} |",
        f"| Indicator rows | {run_meta['indicator_rows']:,} |",
        f"| Annual rows | {run_meta['annual_rows']:,} |",
        f"| Network calls | {run_meta['network_calls']} |",
        f"| Cache hits | {run_meta['cache_hits']} |",
        "",
        "## Check results",
        "",
        f"**{counts['PASS']} pass / {counts['WARN']} warn / {counts['FAIL']} fail**",
        "",
        "| Status | Check | Detail |",
        "| --- | --- | --- |",
    ]
    for r in results:
        lines.append(f"| {r.status} | `{r.name}` | {r.detail} |")
    lines.append("")

    # Flag breakdown.
    flag_counts: dict[str, int] = {}
    for s in weather.loc[weather["qc_flags"].ne(""), "qc_flags"]:
        for code in str(s).split(";"):
            flag_counts[code] = flag_counts.get(code, 0) + 1
    if flag_counts:
        lines += [
            "## QC flag breakdown",
            "",
            "Flags mark rows for review. No row is removed or modified because of a flag.",
            "",
            "| Flag | Rows |",
            "| --- | ---: |",
        ]
        for code, n in sorted(flag_counts.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{code}` | {n:,} |")
        lines.append("")

    # DST mismatch by city.
    dst = weather[weather["dst_offset_mismatch"]]
    if len(dst):
        by_city = dst.groupby("city_id").size().sort_values(ascending=False)
        lines += [
            "## Daylight-saving offset mismatch",
            "",
            "Open-Meteo reports one fixed UTC offset for the entire requested range and "
            "ignores DST transitions. For cities that observe DST, the reported offset "
            "is therefore wrong for part of the year. `utc_offset_seconds_true` carries "
            "the correct per-date offset; the affected rows are flagged "
            "`DST_OFFSET_MISMATCH`. Sunrise/sunset times for these rows are shifted by "
            "the offset difference and should not be compared across the transition.",
            "",
            "| City | Affected rows |",
            "| --- | ---: |",
        ]
        for cid, n in by_city.items():
            lines.append(f"| `{cid}` | {n:,} |")
        lines.append("")

    # Polar sentinels.
    polar = weather[weather["polar_condition"].isin(["polar_night", "midnight_sun"])]
    if len(polar):
        by_city = polar.groupby(["city_id", "polar_condition"]).size()
        lines += [
            "## Polar conditions",
            "",
            "During polar night and midnight sun the API emits sentinel sunrise/sunset "
            "values (`T00:00`) instead of nulls. These are nulled in "
            "`sunrise_local` / `sunset_local` and flagged `SUNRISE_SUNSET_SENTINEL`.",
            "",
            "| City | Condition | Days |",
            "| --- | --- | ---: |",
        ]
        for (cid, cond), n in by_city.items():
            lines.append(f"| `{cid}` | {cond} | {n:,} |")
        lines.append("")

    # Indicator missingness.
    miss = (
        indicators.groupby("indicator_name")["is_missing"]
        .agg(["mean", "size"])
        .assign(pct=lambda d: (d["mean"] * 100).round(2))
        .sort_values("pct", ascending=False)
    )
    lines += [
        "## Indicator completeness",
        "",
        "| Indicator | Missing % | Observations |",
        "| --- | ---: | ---: |",
    ]
    for name, row in miss.iterrows():
        lines.append(f"| `{name}` | {row['pct']:.2f}% | {int(row['size']):,} |")
    lines.append("")

    # Known limitations.
    lines += [
        "## Known limitations",
        "",
        "- **Grid snapping.** Open-Meteo samples the centre of an ERA5 grid cell "
        "(~0.25 deg, roughly 25 km). `coordinate_snap_km` in `city_dim.csv` reports "
        "how far the sampled cell sits from the requested city centre. Cities in "
        "complex terrain (e.g. Lhasa) can differ substantially in elevation.",
        "- **Reanalysis, not station data.** Values are ERA5 reanalysis output, not "
        "direct observations. They are suitable for cross-city comparison and trend "
        "analysis, not for site-specific engineering use.",
        "- **Fixed UTC offset.** As described above, the API's offset ignores DST.",
        "- **Provisional tail.** ERA5 is published with roughly a 5-day lag, so the "
        "pipeline ends the range 5 days before today to avoid a trailing window of "
        "provisional or filled values.",
        "- **Indicator lag.** World Bank indicators lag by one or more years; the "
        "most recent weather years therefore carry null indicators. This is expected.",
        "- **Annual aggregation and partial years.** A city-year with fewer than 365/366 "
        "days (typically the first or last year of the range) has `coverage_pct < 100`. "
        "Annual totals such as `precipitation_total_mm` are not adjusted for this and "
        "should be compared only across years with equal coverage.",
        "",
    ]

    path.write_text("\n".join(lines), encoding="utf-8")
