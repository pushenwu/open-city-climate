# Data Dictionary

Generated 2026-12-29T03:07:53+00:00 by `python -m open_city_climate.cli`.

All files live in `data/processed/`, UTF-8 encoded with a header row.
Missing values are written as empty fields. `weather_daily.csv.gz` is gzip-compressed and reads transparently with `pandas.read_csv`.

## `weather_daily.csv.gz`

Daily weather observations, one row per (city_id, date). Primary key: `city_id` + `date`. Every anomaly is recorded in `qc_flags`; no row is dropped or clipped.

**52,512 rows x 45 columns**

| Column | Type | Null % | Description |
| --- | --- | ---: | --- |
| `city_id` | `str` | 0.00% | Stable slug identifier for the city (primary key component). |
| `date` | `datetime64[us]` | 0.00% | Local calendar date (ISO 8601) as defined by the city's IANA timezone. |
| `year` | `int32` | 0.00% | Calendar year of `date`. |
| `month` | `int32` | 0.00% | Calendar month of `date` (1-12). |
| `day` | `int32` | 0.00% | Day of month of `date` (1-31). |
| `quarter` | `int32` | 0.00% | Calendar quarter of `date` (1-4). |
| `day_of_year` | `int32` | 0.00% | Ordinal day within the year (1-366). |
| `iso_week` | `int64` | 0.00% | ISO-8601 week number. |
| `is_weekend` | `bool` | 0.00% | True when `date` falls on Saturday or Sunday. |
| `temperature_2m_max` | `float64` | 0.00% | Daily maximum 2 m air temperature (degC). |
| `temperature_2m_min` | `float64` | 0.00% | Daily minimum 2 m air temperature (degC). |
| `temperature_2m_mean` | `float64` | 0.00% | Daily mean 2 m air temperature (degC). |
| `temperature_range_c` | `float64` | 0.00% | Derived: `temperature_2m_max - temperature_2m_min` (degC). |
| `apparent_temperature_max` | `float64` | 0.00% | Daily maximum apparent (feels-like) temperature (degC). |
| `apparent_temperature_min` | `float64` | 0.00% | Daily minimum apparent (feels-like) temperature (degC). |
| `apparent_temperature_mean` | `float64` | 0.00% | Daily mean apparent (feels-like) temperature (degC). |
| `precipitation_sum` | `float64` | 0.00% | Total precipitation, rain + snow (mm). |
| `rain_sum` | `float64` | 0.00% | Rainfall only (mm). |
| `snowfall_sum` | `float64` | 0.00% | Snowfall depth (cm) -- note the unit differs from rain. |
| `precipitation_hours` | `float64` | 0.00% | Hours during the day with precipitation (h). |
| `is_precip_day` | `bool` | 0.00% | True when `precipitation_sum >= 0.1 mm`. |
| `is_snow_day` | `bool` | 0.00% | True when `snowfall_sum > 0`. |
| `sunshine_duration` | `float64` | 0.00% | Seconds of bright sunshine (direct irradiance > 120 W/m2). |
| `daylight_duration` | `float64` | 0.00% | Seconds between sunrise and sunset. |
| `sunshine_hours` | `float64` | 0.00% | Derived: `sunshine_duration / 3600` (h). |
| `daylight_hours` | `float64` | 0.00% | Derived: `daylight_duration / 3600` (h). |
| `sunshine_pct_of_daylight` | `float64` | 0.00% | Derived: sunshine as a percentage of daylight (%). |
| `sunrise_local` | `object` | 0.00% | Local sunrise time as HH:MM. Null when the API returned a polar sentinel. |
| `sunset_local` | `object` | 0.00% | Local sunset time as HH:MM. Null when the API returned a polar sentinel. |
| `polar_condition` | `str` | 0.00% | `polar_night`, `midnight_sun` or `normal`, derived from daylight duration. |
| `wind_speed_10m_max` | `float64` | 0.00% | Daily maximum 10 m wind speed (km/h). |
| `wind_gusts_10m_max` | `float64` | 0.00% | Daily maximum 10 m wind gust (km/h). |
| `wind_direction_10m_dominant` | `int64` | 0.00% | Dominant wind direction (degrees, 0 = north). |
| `wind_dir_cardinal` | `str` | 0.00% | Derived 16-point compass label for the dominant direction. |
| `wind_speed_max_ms` | `float64` | 0.00% | Derived: `wind_speed_10m_max / 3.6` (m/s). |
| `wind_gusts_max_ms` | `float64` | 0.00% | Derived: `wind_gusts_10m_max / 3.6` (m/s). |
| `shortwave_radiation_sum` | `float64` | 0.00% | Daily shortwave radiation total (MJ/m2). |
| `et0_fao_evapotranspiration` | `float64` | 0.00% | FAO-56 Penman-Monteith reference evapotranspiration (mm). |
| `weather_code` | `int64` | 0.00% | WMO 4677 weather interpretation code. |
| `weather_description` | `str` | 0.00% | Human-readable label for `weather_code`. |
| `weather_group` | `str` | 0.00% | Coarse grouping of `weather_code` (clear/cloudy/fog/rain/snow/...). |
| `utc_offset_seconds_true` | `int64` | 0.00% | UTC offset recomputed from the IANA timezone for this specific date. |
| `dst_offset_mismatch` | `bool` | 0.00% | True when the API offset differs from the true offset (DST artefact). |
| `qc_flags` | `object` | 0.00% | Semicolon-separated QC flag codes. Empty string means the row is clean. |
| `qc_flag_count` | `int64` | 0.00% | Number of QC flags on the row. |

## `city_dim.csv`

City dimension table with requested vs. sampled coordinates.

**12 rows x 17 columns**

| Column | Type | Null % | Description |
| --- | --- | ---: | --- |
| `city_id` | `str` | 0.00% | Stable slug identifier for the city (primary key component). |
| `city_name` | `str` | 0.00% | English city name. |
| `city_name_zh` | `str` | 0.00% | Chinese city name. |
| `country_iso3` | `str` | 0.00% | ISO 3166-1 alpha-3 country code. |
| `timezone` | `str` | 0.00% | IANA timezone used to define the local day. |
| `is_capital` | `bool` | 0.00% | True when the city is the national capital. |
| `requested_latitude` | `float64` | 0.00% | City-centre latitude supplied in config/cities.yaml. |
| `requested_longitude` | `float64` | 0.00% | City-centre longitude supplied in config/cities.yaml. |
| `grid_latitude` | `float64` | 0.00% | Latitude of the ERA5 grid cell actually sampled (snapped from the request). |
| `grid_longitude` | `float64` | 0.00% | Longitude of the ERA5 grid cell actually sampled (snapped from the request). |
| `coordinate_snap_km` | `float64` | 0.00% | Great-circle distance between requested and sampled coordinates (km). |
| `grid_elevation_m` | `float64` | 0.00% | Elevation of the sampled grid cell from a 90 m DEM (m). |
| `utc_offset_seconds_api` | `int64` | 0.00% | UTC offset reported by the API. Fixed for the whole range; ignores DST. |
| `first_date` | `object` | 0.00% | First date present for this city in the dataset. |
| `last_date` | `object` | 0.00% | Last date present for this city in the dataset. |
| `row_count` | `int64` | 0.00% | Number of daily rows for this city. |
| `notes` | `str` | 0.00% | Free-text caveat for this record. |

## `country_indicators.csv`

Tidy long table of World Bank country indicators. Primary key: `country_iso3` + `indicator_id` + `year`. The full grid is materialised, so a missing observation is an explicit null row rather than an absent row.

**88 rows x 11 columns**

| Column | Type | Null % | Description |
| --- | --- | ---: | --- |
| `country_iso3` | `str` | 0.00% | ISO 3166-1 alpha-3 country code. |
| `country_name` | `str` | 0.00% | Country name as published by the World Bank. |
| `indicator_id` | `str` | 0.00% | World Bank indicator code (primary key component). |
| `indicator_name` | `str` | 0.00% | Snake-case short name for the indicator. |
| `indicator_label` | `str` | 0.00% | Human-readable indicator label. |
| `unit` | `str` | 0.00% | Unit of measurement. |
| `year` | `int64` | 0.00% | Calendar year of `date`. |
| `value` | `float64` | 5.68% | Indicator value. Null when the World Bank has no observation. |
| `is_missing` | `bool` | 0.00% | True when `value` is null. |
| `out_of_plausible_range` | `bool` | 0.00% | True when `value` falls outside the configured plausible range. |
| `obs_status` | `object` | 100.00% | World Bank observation status code, when present. |

## `country_dim.csv`

Country dimension table from the World Bank country endpoint.

**1 rows x 9 columns**

| Column | Type | Null % | Description |
| --- | --- | ---: | --- |
| `country_iso3` | `str` | 0.00% | ISO 3166-1 alpha-3 country code. |
| `country_iso2` | `str` | 0.00% | ISO 3166-1 alpha-2 country code. |
| `country_name` | `str` | 0.00% | Country name as published by the World Bank. |
| `region` | `str` | 0.00% | World Bank region. |
| `income_level` | `str` | 0.00% | World Bank income group. |
| `lending_type` | `str` | 0.00% | World Bank lending category. |
| `capital_city` | `str` | 0.00% | Capital city name per the World Bank. |
| `wb_longitude` | `float64` | 0.00% | Country centroid longitude per the World Bank. |
| `wb_latitude` | `float64` | 0.00% | Country centroid latitude per the World Bank. |

## `city_climate_annual.csv`

Analysis-ready annual table joining city-level weather aggregates with country-level indicators. Join key: `country_iso3` + `year`.

**144 rows x 45 columns**

| Column | Type | Null % | Description |
| --- | --- | ---: | --- |
| `city_id` | `str` | 0.00% | Stable slug identifier for the city (primary key component). |
| `city_name` | `str` | 0.00% | English city name. |
| `city_name_zh` | `str` | 0.00% | Chinese city name. |
| `country_iso3` | `str` | 0.00% | ISO 3166-1 alpha-3 country code. |
| `year` | `int32` | 0.00% | Calendar year of `date`. |
| `days_observed` | `int64` | 0.00% | Number of daily rows present for this city-year. |
| `days_with_temperature` | `int64` | 0.00% | Number of days with a non-null mean temperature. |
| `temp_mean_c` | `float64` | 0.00% | Annual mean of daily mean temperature (degC). |
| `temp_max_c` | `float64` | 0.00% | Annual maximum of daily maximum temperature (degC). |
| `temp_min_c` | `float64` | 0.00% | Annual minimum of daily minimum temperature (degC). |
| `temp_range_mean_c` | `float64` | 0.00% | Annual mean of the daily temperature range (degC). |
| `apparent_temp_mean_c` | `float64` | 0.00% | Annual mean apparent temperature (degC). |
| `precipitation_total_mm` | `float64` | 0.00% | Annual total precipitation (mm). |
| `rain_total_mm` | `float64` | 0.00% | Annual total rainfall (mm). |
| `snowfall_total_cm` | `float64` | 0.00% | Annual total snowfall depth (cm). |
| `precip_days` | `int64` | 0.00% | Days with precipitation >= 0.1 mm. |
| `snow_days` | `int64` | 0.00% | Days with snowfall. |
| `sunshine_hours_total` | `float64` | 0.00% | Annual total bright sunshine (h). |
| `daylight_hours_mean` | `float64` | 0.00% | Annual mean daylight length (h). |
| `wind_speed_max_kmh` | `float64` | 0.00% | Annual maximum wind speed (km/h). |
| `wind_gusts_max_kmh` | `float64` | 0.00% | Annual maximum wind gust (km/h). |
| `radiation_total_mj_m2` | `float64` | 0.00% | Annual total shortwave radiation (MJ/m2). |
| `et0_total_mm` | `float64` | 0.00% | Annual total reference evapotranspiration (mm). |
| `hot_days` | `int64` | 0.00% | Days with maximum temperature >= 30 degC. |
| `frost_days` | `int64` | 0.00% | Days with minimum temperature < 0 degC. |
| `heating_degree_days` | `float64` | 0.00% | Heating degree days, base 18 degC. |
| `cooling_degree_days` | `float64` | 0.00% | Cooling degree days, base 18 degC. |
| `qc_flagged_days` | `int64` | 0.00% | Days carrying at least one QC flag. |
| `expected_days` | `int64` | 0.00% | Days in the calendar year (365 or 366). |
| `coverage_pct` | `float64` | 0.00% | `days_observed / expected_days * 100`. |
| `timezone` | `str` | 0.00% | IANA timezone used to define the local day. |
| `is_capital` | `bool` | 0.00% | True when the city is the national capital. |
| `grid_latitude` | `float64` | 0.00% | Latitude of the ERA5 grid cell actually sampled (snapped from the request). |
| `grid_longitude` | `float64` | 0.00% | Longitude of the ERA5 grid cell actually sampled (snapped from the request). |
| `grid_elevation_m` | `float64` | 0.00% | Elevation of the sampled grid cell from a 90 m DEM (m). |
| `coordinate_snap_km` | `float64` | 0.00% | Great-circle distance between requested and sampled coordinates (km). |
| `co2_tonnes_per_capita` | `float64` | 16.67% | CO2 emissions excluding LULUCF per capita (t CO2e) (t CO2e). Joined from World Bank indicator `EN.GHG.CO2.PC.CE.AR5` at country-year level. |
| `energy_use_kg_oil_per_capita` | `float64` | 16.67% | Energy use (kg of oil equivalent per capita) (kg oil equivalent). Joined from World Bank indicator `EG.USE.PCAP.KG.OE` at country-year level. |
| `forest_area_pct` | `float64` | 16.67% | Forest area (% of land area) (percent). Joined from World Bank indicator `AG.LND.FRST.ZS` at country-year level. |
| `gdp_growth_pct` | `float64` | 8.33% | GDP growth (annual %) (percent). Joined from World Bank indicator `NY.GDP.MKTP.KD.ZG` at country-year level. |
| `gdp_per_capita_usd` | `float64` | 8.33% | GDP per capita (current US$) (USD). Joined from World Bank indicator `NY.GDP.PCAP.CD` at country-year level. |
| `pm25_annual_ug_m3` | `float64` | 25.00% | PM2.5 air pollution, mean annual exposure (ug/m3). Joined from World Bank indicator `EN.ATM.PM25.MC.M3` at country-year level. |
| `population_total` | `float64` | 8.33% | Population, total (persons). Joined from World Bank indicator `SP.POP.TOTL` at country-year level. |
| `urban_population_pct` | `float64` | 8.33% | Urban population (% of total population) (percent). Joined from World Bank indicator `SP.URB.TOTL.IN.ZS` at country-year level. |
| `indicators_available` | `int64` | 0.00% | Count of non-null country indicators joined to this city-year. |
