"""World Bank cleaning: raw API rows -> tidy long frame + country dimension.

Cleaning steps
--------------
1. Flatten the nested ``indicator`` / ``country`` objects.
2. Normalise country codes to ISO-3166-1 alpha-3. Rows whose ISO3 is blank
   belong to World Bank *aggregates* (e.g. "World", "East Asia & Pacific")
   and are dropped.
3. Materialise the **full** country x indicator x year grid. The API omits rows
   entirely for country/indicator pairs that have no data, which makes
   "missing" indistinguishable from "never asked". After this step every
   combination exists and absence is an explicit ``NaN`` with
   ``is_missing = True``.
4. Deduplicate on ``(country_iso3, indicator_id, year)``.
5. Flag values outside the per-indicator plausible range.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .config import Config

# Explicit column list so an empty API response still yields a usable frame.
_COUNTRY_DIM_COLUMNS = [
    "country_iso3",
    "country_iso2",
    "country_name",
    "region",
    "income_level",
    "lending_type",
    "capital_city",
    "wb_longitude",
    "wb_latitude",
] 


def clean_indicators(raw_rows: list[dict[str, Any]], cfg: Config) -> pd.DataFrame:
    """Return a tidy long frame of country indicators."""
    records = []
    for r in raw_rows:
        iso3 = (r.get("countryiso3code") or "").strip()
        if not iso3:
            continue  # aggregate row, not a country
        records.append(
            {
                "country_iso3": iso3,
                "country_name": (r.get("country") or {}).get("value"),
                "indicator_id": r.get("_indicator_id") or (r.get("indicator") or {}).get("id"),
                "indicator_label_api": (r.get("indicator") or {}).get("value"),
                "year": pd.to_numeric(r.get("date"), errors="coerce"),
                "value": pd.to_numeric(r.get("value"), errors="coerce"),
                "obs_status": (r.get("obs_status") or "").strip() or None,
                "decimal": r.get("decimal"),
            }
        )

    if not records:
        raise RuntimeError("no World Bank indicator rows were parsed")

    df = pd.DataFrame(records)
    df["year"] = df["year"].astype("Int64")
    df = df.dropna(subset=["year", "indicator_id"])

    # Keep only countries we actually cover.
    covered = set(cfg.countries)
    df = df[df["country_iso3"].isin(covered)].copy()

    # Deduplicate before building the grid so counts stay honest.
    df = df.drop_duplicates(subset=["country_iso3", "indicator_id", "year"], keep="first")

    # -- materialise the full grid ----------------------------------------
    y0, y1 = cfg.wb_year_range
    years = list(range(y0, y1 + 1))
    grid = pd.MultiIndex.from_product(
        [sorted(covered), [i.id for i in cfg.indicators], years],
        names=["country_iso3", "indicator_id", "year"],
    ).to_frame(index=False)

    df = grid.merge(df, on=["country_iso3", "indicator_id", "year"], how="left")

    # Attach indicator metadata from config (authoritative over API labels).
    meta = pd.DataFrame(
        [
            {
                "indicator_id": i.id,
                "indicator_name": i.name,
                "indicator_label": i.label,
                "unit": i.unit,
                "range_lo": i.plausible_range[0],
                "range_hi": i.plausible_range[1],
            }
            for i in cfg.indicators
        ]
    )
    df = df.merge(meta, on="indicator_id", how="left")

    # Fill country names for grid rows the API never returned.
    names = (
        df.dropna(subset=["country_name"])
        .groupby("country_iso3")["country_name"]
        .first()
        .to_dict()
    )
    df["country_name"] = df["country_iso3"].map(names)

    df["is_missing"] = df["value"].isna()

    lo, hi = df["range_lo"], df["range_hi"]
    df["out_of_plausible_range"] = df["value"].notna() & ((df["value"] < lo) | (df["value"] > hi))

    df = df.drop(columns=["range_lo", "range_hi", "indicator_label_api", "decimal"])

    ordered = [
        "country_iso3", "country_name", "indicator_id", "indicator_name",
        "indicator_label", "unit", "year", "value", "is_missing",
        "out_of_plausible_range", "obs_status",
    ]
    return df[ordered].sort_values(["country_iso3", "indicator_name", "year"]).reset_index(drop=True)


def clean_country_metadata(raw_rows: list[dict[str, Any]], cfg: Config) -> pd.DataFrame:
    """Return a country dimension table."""
    covered = set(cfg.countries)
    records = []
    for r in raw_rows:
        iso3 = (r.get("id") or "").strip()
        if iso3 not in covered:
            continue
        records.append(
            {
                "country_iso3": iso3,
                "country_iso2": (r.get("iso2Code") or "").strip() or None,
                "country_name": r.get("name"),
                "region": (r.get("region") or {}).get("value"),
                "income_level": (r.get("incomeLevel") or {}).get("value"),
                "lending_type": (r.get("lendingType") or {}).get("value"),
                "capital_city": (r.get("capitalCity") or "").strip() or None,
                "wb_longitude": pd.to_numeric(r.get("longitude"), errors="coerce"),
                "wb_latitude": pd.to_numeric(r.get("latitude"), errors="coerce"),
            }
        )

    df = pd.DataFrame(records, columns=_COUNTRY_DIM_COLUMNS)
    df = df.drop_duplicates(subset=["country_iso3"], keep="first")
    missing = covered - set(df["country_iso3"])
    if missing:
        # Not fatal -- some territories lack metadata -- but it must be visible.
        filler = pd.DataFrame(
            [{"country_iso3": iso3, "country_name": None} for iso3 in sorted(missing)],
            columns=_COUNTRY_DIM_COLUMNS,
        )
        df = pd.concat([df, filler], ignore_index=True)
    return df.sort_values("country_iso3").reset_index(drop=True)
