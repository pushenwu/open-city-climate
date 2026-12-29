# Data Quality Report

Generated 2026-12-29T03:07:53+00:00 by pipeline version `0.1.0`.

## Run summary

| Metric | Value |
| --- | ---: |
| Weather rows | 52,512 |
| Indicator rows | 88 |
| Annual rows | 144 |
| Network calls | 9 |
| Cache hits | 2 |

## Check results

**16 pass / 0 warn / 0 fail**

| Status | Check | Detail |
| --- | --- | --- |
| PASS | `weather.primary_key_unique` | 0 duplicate (city_id, date) rows |
| PASS | `weather.primary_key_not_null` | 0 rows with null city_id or date |
| PASS | `weather.date_continuity` | 0 cities with missing calendar days |
| PASS | `weather.null_rate` | 0 columns above 5% null |
| PASS | `weather.qc_flags` | 0 rows (0.0%) carry at least one QC flag |
| PASS | `weather.qc_flag_breakdown` | 0 distinct flag codes |
| PASS | `weather.fk_city_dim` | 0 city_id values absent from city_dim |
| PASS | `indicators.primary_key_unique` | 0 duplicate (country, indicator, year) rows |
| PASS | `indicators.grid_complete` | 88 rows vs 88 expected from the full grid |
| PASS | `indicators.missing_rate` | worst indicator missing rate 18.18% |
| PASS | `indicators.out_of_plausible_range` | 0 values outside the configured plausible range |
| PASS | `indicators.country_coverage` | 0 unexpected country codes |
| PASS | `merge.fk_city_country` | 0 countries missing from country_dim |
| PASS | `merge.fk_annual_city` | 0 annual rows reference unknown cities |
| PASS | `merge.annual_coverage` | 0 city-years below 95% day coverage |
| PASS | `merge.indicator_join` | 12 city-years have no country indicators (expected for weather years beyond the World Bank range) |

## Indicator completeness

| Indicator | Missing % | Observations |
| --- | ---: | ---: |
| `pm25_annual_ug_m3` | 18.18% | 11 |
| `co2_tonnes_per_capita` | 9.09% | 11 |
| `forest_area_pct` | 9.09% | 11 |
| `energy_use_kg_oil_per_capita` | 9.09% | 11 |
| `gdp_growth_pct` | 0.00% | 11 |
| `gdp_per_capita_usd` | 0.00% | 11 |
| `population_total` | 0.00% | 11 |
| `urban_population_pct` | 0.00% | 11 |

## Known limitations

- **Grid snapping.** Open-Meteo samples the centre of an ERA5 grid cell (~0.25 deg, roughly 25 km). `coordinate_snap_km` in `city_dim.csv` reports how far the sampled cell sits from the requested city centre. Cities in complex terrain (e.g. Lhasa) can differ substantially in elevation.
- **Reanalysis, not station data.** Values are ERA5 reanalysis output, not direct observations. They are suitable for cross-city comparison and trend analysis, not for site-specific engineering use.
- **Fixed UTC offset.** As described above, the API's offset ignores DST.
- **Provisional tail.** ERA5 is published with roughly a 5-day lag, so the pipeline ends the range 5 days before today to avoid a trailing window of provisional or filled values.
- **Indicator lag.** World Bank indicators lag by one or more years; the most recent weather years therefore carry null indicators. This is expected.
- **Annual aggregation and partial years.** A city-year with fewer than 365/366 days (typically the first or last year of the range) has `coverage_pct < 100`. Annual totals such as `precipitation_total_mm` are not adjusted for this and should be compared only across years with equal coverage.
