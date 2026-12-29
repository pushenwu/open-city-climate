"""Pipeline entry point: fetch -> clean -> merge -> validate -> report."""

from __future__ import annotations

import argparse
import dataclasses
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import __version__
from .clean_indicators import clean_country_metadata, clean_indicators
from .clean_weather import clean_weather
from .config import load_config
from .fetch import Fetcher, RateLimitError
from .merge import aggregate_annual, merge_annual
from .quality import CheckResult, check_indicators, check_merge, check_weather
from .report import OUTPUT_FILENAMES, write_data_dictionary, write_quality_report
from .viz import write_dashboard
from .source_open_meteo import fetch_weather
from .source_world_bank import fetch_country_metadata, fetch_indicators


def _log(msg: str) -> None:
    print(f"[occ] {msg}", flush=True)


def build(force: bool = False, limit: int | None = None) -> int:
    cfg = load_config()
    if limit is not None:
        if limit < 1:
            raise ValueError("--limit must be >= 1")
        cfg = dataclasses.replace(cfg, cities=cfg.cities[:limit])

    fetcher = Fetcher(cfg.raw_dir, force=force)

    _log(f"cities={len(cfg.cities)} countries={len(cfg.countries)} indicators={len(cfg.indicators)}")

    try:
        _log("fetching weather from Open-Meteo ...")
        raw_weather = fetch_weather(cfg, fetcher)
        _log("fetching indicators from World Bank ...")
        raw_ind = fetch_indicators(cfg, fetcher)
        raw_meta = fetch_country_metadata(cfg, fetcher)
    finally:
        fetcher.close()

    _log(
        f"fetch done: {fetcher.network_calls} network calls, "
        f"{fetcher.cache_hits} cache hits"
    )
    if fetcher.quota_remaining is not None and fetcher.quota_limit:
        _log(
            f"API quota: {fetcher.quota_remaining:.0f}/{fetcher.quota_limit:.0f} "
            "units remaining this hour"
        )

    _log("cleaning weather ...")
    weather, city_dim = clean_weather(raw_weather, cfg)
    _log(f"  weather_daily: {len(weather):,} rows x {len(weather.columns)} cols")

    _log("cleaning indicators ...")
    indicators = clean_indicators(raw_ind, cfg)
    country_dim = clean_country_metadata(raw_meta, cfg)
    _log(f"  country_indicators: {len(indicators):,} rows")
    _log(f"  country_dim: {len(country_dim)} rows")

    _log("aggregating and merging ...")
    annual = aggregate_annual(weather)
    merged = merge_annual(annual, indicators, city_dim)
    _log(f"  city_climate_annual: {len(merged):,} rows x {len(merged.columns)} cols")

    _log("validating ...")
    results: list[CheckResult] = []
    results += check_weather(weather, city_dim)
    results += check_indicators(indicators, cfg.countries)
    results += check_merge(merged, city_dim, country_dim)

    for r in results:
        _log(f"  [{r.status}] {r.name}: {r.detail}")

    _log("writing outputs ...")
    cfg.processed_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "weather_daily": weather,
        "city_dim": city_dim,
        "country_indicators": indicators,
        "country_dim": country_dim,
        "city_climate_annual": merged,
    }
    for name, df in outputs.items():
        filename = OUTPUT_FILENAMES.get(name, f"{name}.csv")
        path = cfg.processed_dir / filename
        df.to_csv(
            path,
            index=False,
            encoding="utf-8",
            compression="gzip" if filename.endswith(".gz") else None,
        )
        size_mb = path.stat().st_size / 1024 / 1024
        _log(f"  wrote {filename} ({size_mb:.2f} MB)")

    run_meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pipeline_version": __version__,
        "network_calls": fetcher.network_calls,
        "cache_hits": fetcher.cache_hits,
        "weather_rows": len(weather),
        "indicator_rows": len(indicators),
        "annual_rows": len(merged),
    }
    write_data_dictionary(cfg, outputs)
    write_quality_report(cfg, results, run_meta, weather, indicators)
    _log(f"  wrote docs/DATA_DICTIONARY.md and docs/QUALITY_REPORT.md")

    dash = write_dashboard(cfg, weather, merged, city_dim, country_dim, indicators)
    _log(f"  wrote {Path(dash).name}")

    blocking = [r for r in results if r.blocking]
    if blocking:
        _log(f"FAILED: {len(blocking)} blocking check(s)")
        return 1
    _log("done")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="occ",
        description="Build the open-city-climate dataset.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="ignore the raw cache and refetch everything",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="build only the first N cities (smoke test; reuses the same cache keys)",
    )
    args = parser.parse_args(argv)
    try:
        return build(force=args.force, limit=args.limit)
    except RateLimitError as exc:
        _log(f"RATE LIMITED: {exc}")
        _log("Nothing was lost -- re-run the same command after the quota resets.")
        return 3
    except Exception as exc:  # noqa: BLE001 - top-level CLI guard
        _log(f"ERROR: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
