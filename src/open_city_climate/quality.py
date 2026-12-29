"""Dataset validation.

Every check returns a :class:`CheckResult`; the pipeline never aborts on a
warning. Hard failures (``status == "FAIL"``) do stop the build, because
publishing a dataset with a broken primary key is worse than publishing nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class CheckResult:
    name: str
    status: str  # PASS | WARN | FAIL
    detail: str
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def blocking(self) -> bool:
        return self.status == "FAIL"


def _status(ok: bool, warn: bool = False) -> str:
    if not ok:
        return "FAIL"
    return "WARN" if warn else "PASS"


def check_weather(weather: pd.DataFrame, city_dim: pd.DataFrame) -> list[CheckResult]:
    out: list[CheckResult] = []

    dup = int(weather.duplicated(subset=["city_id", "date"]).sum())
    out.append(
        CheckResult(
            "weather.primary_key_unique",
            _status(dup == 0),
            f"{dup} duplicate (city_id, date) rows",
            {"duplicates": dup, "rows": len(weather)},
        )
    )

    null_key = int(weather[["city_id", "date"]].isna().any(axis=1).sum())
    out.append(
        CheckResult(
            "weather.primary_key_not_null",
            _status(null_key == 0),
            f"{null_key} rows with null city_id or date",
            {"null_keys": null_key},
        )
    )

    # Date continuity per city.
    gaps: dict[str, int] = {}
    for cid, grp in weather.groupby("city_id"):
        dates = pd.to_datetime(grp["date"]).sort_values()
        expected = (dates.max() - dates.min()).days + 1
        missing = expected - len(dates)
        if missing:
            gaps[cid] = int(missing)
    out.append(
        CheckResult(
            "weather.date_continuity",
            _status(not gaps, warn=bool(gaps)),
            f"{len(gaps)} cities with missing calendar days",
            {"gaps_by_city": gaps},
        )
    )

    null_rate = (weather.isna().mean() * 100).round(3)
    heavy = null_rate[null_rate > 5].to_dict()
    out.append(
        CheckResult(
            "weather.null_rate",
            _status(True, warn=bool(heavy)),
            f"{len(heavy)} columns above 5% null",
            {"null_pct_over_5": heavy},
        )
    )

    flagged = int((weather["qc_flag_count"] > 0).sum())
    pct = round(flagged / len(weather) * 100, 3) if len(weather) else 0.0
    out.append(
        CheckResult(
            "weather.qc_flags",
            _status(True, warn=pct > 5),
            f"{flagged} rows ({pct}%) carry at least one QC flag",
            {"flagged_rows": flagged, "flagged_pct": pct},
        )
    )

    # Flag breakdown.
    counts: dict[str, int] = {}
    for s in weather.loc[weather["qc_flags"].ne(""), "qc_flags"]:
        for code in str(s).split(";"):
            counts[code] = counts.get(code, 0) + 1
    out.append(
        CheckResult(
            "weather.qc_flag_breakdown",
            "PASS",
            f"{len(counts)} distinct flag codes",
            {"counts": dict(sorted(counts.items(), key=lambda kv: -kv[1]))},
        )
    )

    unknown_city = set(weather["city_id"]) - set(city_dim["city_id"])
    out.append(
        CheckResult(
            "weather.fk_city_dim",
            _status(not unknown_city),
            f"{len(unknown_city)} city_id values absent from city_dim",
            {"unknown": sorted(unknown_city)},
        )
    )

    return out


def check_indicators(indicators: pd.DataFrame, cfg_countries: list[str]) -> list[CheckResult]:
    out: list[CheckResult] = []

    dup = int(
        indicators.duplicated(subset=["country_iso3", "indicator_id", "year"]).sum()
    )
    out.append(
        CheckResult(
            "indicators.primary_key_unique",
            _status(dup == 0),
            f"{dup} duplicate (country, indicator, year) rows",
            {"duplicates": dup, "rows": len(indicators)},
        )
    )

    expected = len(cfg_countries) * indicators["indicator_id"].nunique() * indicators["year"].nunique()
    out.append(
        CheckResult(
            "indicators.grid_complete",
            _status(len(indicators) == expected),
            f"{len(indicators)} rows vs {expected} expected from the full grid",
            {"rows": len(indicators), "expected": expected},
        )
    )

    miss = (
        indicators.groupby("indicator_name")["is_missing"]
        .mean()
        .mul(100)
        .round(2)
        .sort_values(ascending=False)
        .to_dict()
    )
    worst = max(miss.values()) if miss else 0.0
    out.append(
        CheckResult(
            "indicators.missing_rate",
            _status(True, warn=worst > 40),
            f"worst indicator missing rate {worst}%",
            {"missing_pct_by_indicator": miss},
        )
    )

    oor = int(indicators["out_of_plausible_range"].sum())
    out.append(
        CheckResult(
            "indicators.out_of_plausible_range",
            _status(True, warn=oor > 0),
            f"{oor} values outside the configured plausible range",
            {"count": oor},
        )
    )

    unknown = set(indicators["country_iso3"]) - set(cfg_countries)
    out.append(
        CheckResult(
            "indicators.country_coverage",
            _status(not unknown),
            f"{len(unknown)} unexpected country codes",
            {"unexpected": sorted(unknown)},
        )
    )

    return out


def check_merge(
    annual: pd.DataFrame,
    city_dim: pd.DataFrame,
    country_dim: pd.DataFrame,
) -> list[CheckResult]:
    out: list[CheckResult] = []

    missing_country = set(city_dim["country_iso3"]) - set(country_dim["country_iso3"])
    out.append(
        CheckResult(
            "merge.fk_city_country",
            _status(not missing_country),
            f"{len(missing_country)} countries missing from country_dim",
            {"missing": sorted(missing_country)},
        )
    )

    orphan = set(annual["city_id"]) - set(city_dim["city_id"])
    out.append(
        CheckResult(
            "merge.fk_annual_city",
            _status(not orphan),
            f"{len(orphan)} annual rows reference unknown cities",
            {"orphan": sorted(orphan)},
        )
    )

    low = annual[annual["coverage_pct"] < 95]
    out.append(
        CheckResult(
            "merge.annual_coverage",
            _status(True, warn=len(low) > 0),
            f"{len(low)} city-years below 95% day coverage",
            {
                "low_coverage": low[["city_id", "year", "coverage_pct"]]
                .head(20)
                .to_dict("records")
            },
        )
    )

    no_ind = int((annual["indicators_available"] == 0).sum())
    out.append(
        CheckResult(
            "merge.indicator_join",
            "PASS",
            f"{no_ind} city-years have no country indicators "
            "(expected for weather years beyond the World Bank range)",
            {"city_years_without_indicators": no_ind},
        )
    )

    return out
