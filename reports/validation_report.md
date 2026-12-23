# Validation Report

- Checks: 16
- Passed: 15
- Failed: 1

| Check | Result | Failing rows | Severity | Details |
|---|---:|---:|---|---|
| required_columns | PASS | 0 | ERROR | Final schema includes required fields |
| valid_dates | PASS | 0 | ERROR | Final date values parse as YYYY-MM-DD |
| utc_start_matches_local_date | PASS | 0 | ERROR | date_utc_start is a valid UTC instant inside local day `date` (Africa/Cairo) |
| valid_city_names | PASS | 0 | ERROR | Only six project cities are permitted |
| tmin_not_above_tmax | PASS | 0 | ERROR | TMIN <= TMAX when both are present |
| temperature_bounds | PASS | 0 | ERROR | TMAX [-90,65] C; TMIN [-90,60] C |
| precipitation_not_negative | PASS | 0 | ERROR | PRCP >= 0 when present |
| open_meteo_dates_in_window | PASS | 0 | ERROR | 1940-01-01..2025-12-31 |
| open_meteo_no_missing_city_days | PASS | 0 | ERROR | expected 188472 city-days, got 188472 |
| unique_source_city_date | PASS | 0 | ERROR | No unexplained duplicate source-city-date keys |
| noaa_raw_reconciliation | PASS | 0 | ERROR | Every raw value slot is missing, rejected or accepted (noaa_row_reconciliation.csv) |
| noaa_row_accounting | PASS | 0 | ERROR | NOAA final rows=75580; rebuilt NOAA rows=75580 |
| years_with_too_many_missing_days | FAIL | 170 | WARNING | City/source/years over 20% missing in any variable; flagged in yearly_climate_summary.csv |
| merge_cardinality | PASS | 0 | ERROR | Source city/date keys unique before outer merge |
| raw_manifest_hashes | PASS | 0 | ERROR | Hash verification results in provenance_audit.csv |
| required_outputs_exist | PASS | 0 | ERROR | Missing:  |

A failed WARNING describes the data and does not stop the run; a failed ERROR gives exit code 2.
Wikipedia table checks are in `wikipedia_validation_report.md`; merged-table checks are in `integration_report.md`.