# Oral Defense Guide — Egyptian Cities Climate History

## 1. Explain the project in plain English.
We build a daily climate dataset for six Egyptian cities using three different kinds of public information. NOAA GHCN-Daily gives station measurements; Open-Meteo gives ERA5 gridded historical estimates; Wikipedia provides monthly climate normals and contextual text. The sources are different in spatial scale, time coverage and meaning, so we retain a `source` field and never average the sources together without an explicit analysis.

NOAA's original `.dly` records store temperatures and precipitation in tenths of their units. Person 1 selected defensible stations for five cities and documented that Mansoura has no selected station. Person 2 obtained Open-Meteo daily arrays for a common 1940–2025 period, saved raw JSON responses and metadata, and merged data by city/date. Person 3 politely cached Wikipedia pages and extracted monthly tables, Celsius/Fahrenheit values, footnotes and text features. The pipeline runs offline: it verifies the raw manifest hashes, rebuilds the NOAA tables from the raw `.dly` files and the Open-Meteo table from the cached raw JSON, re-parses the cached Wikipedia HTML, then cleans, integrates, validates and draws the figures.

Cleaning retains missing values, records rejection reasons and prevents source rows from being treated as duplicates. Transformation creates source-resolved daily, monthly and yearly outputs, plus counts of valid days above 40°C in Cairo and Aswan. Validation checks schema, dates, city labels, temperature ranges, TMIN/TMAX consistency, duplicate keys, row accounting, merge cardinality, manifest hashes and required outputs. Publishing writes the final CSV, dictionary, reports, six figures and logs.

## 2. Team roles and code map
| Person | Responsibility | Main files | Inputs → outputs |
|---|---|---|---|
| 1 | NOAA discovery, profiling, provenance | `NOAA_Station_Discovery_Corrected.ipynb`, `reports/source_evaluation.md`, `reports/data_quality_report.md`, `data/raw/MANIFEST.csv` | NOAA reference and `.dly` files → selected station mapping, raw snapshots, profiles |
| 2 | Open-Meteo ingestion and integration | `src/ingestion/open_meteo.py`, `src/integration/merge_sources.py`, `src/validation/validate_integration.py` | coordinates and cached API responses → daily ERA5 CSV, outer merge, comparison reports |
| 3 | Wikipedia scraping and text | `src/ingestion/wikipedia_scraper.py`, `src/features/text_features.py`, `src/integration/compare_wikipedia.py`, `src/validation/validate_wikipedia.py` | cached HTML / page tables → extracted monthly data, footnotes, text features, comparisons |
| 4 | Cleaning | `src/cleaning/noaa_cleaning.py`, `src/cleaning/general_cleaning.py` (`clean_sources`) | raw `.dly` → cleaned NOAA CSV; cleaned sources → interim CSV, rejected rows, changelog |
| 5 | Dates, summaries, visualization | `src/transformation/date_transform.py`, `src/transformation/climate_aggregation.py`, `src/transformation/transform.py`, `src/visualization/plots.py`, `src/visualization/plots.py` | cleaned source rows and Wikipedia monthly table → final daily/monthly/yearly/heat-day outputs and six figures |
| 6 | Validation and publishing | `src/pipeline.py` (`main`), `src/ingestion/provenance.py`, `src/validation/checks.py`, `config.yaml`, `schedule.md` | manifests and pipeline outputs → validation report, provenance audit, final release files |

## 3. Likely technical questions and answers

### Person 1 — Files & Profiling
1. **Why evaluate sources?** To establish authority, coverage, resolution, units, missingness and limitations before combining. Open `reports/source_evaluation.md`; explain the criteria used to choose NOAA and other sources.
2. **How were NOAA stations selected?** One selected station for Cairo, Alexandria, Aswan, Hurghada and Luxor, using station metadata and coverage; Mansoura has no selected NOAA station. Open `reports/final_noaa_station_selection.csv` and the discovery notebook.
3. **What is a manifest?** A machine-readable provenance register containing file name, source URL, UTC retrieval time, SHA256, row count and notes. Open `data/raw/MANIFEST.csv` and `data/raw/open_meteo/MANIFEST_open_meteo.csv`.
4. **Why SHA256?** It fingerprints file bytes so later changes or corruption can be detected. Open `src/ingestion/provenance.py`, function `digest`, then `audit_manifests`.
5. **How do we profile missing data?** Count missing values and summarize station/year/element coverage; missing observations are not assumed to be zero. Open `reports/data_quality_report.md` and `reports/noaa_missing_summary_by_station.csv`.

### Person 2 — API & Integration
1. **How does the API return daily data?** Open-Meteo returns parallel arrays such as `time`, `temperature_2m_max`, `temperature_2m_min`, and `precipitation_sum`; the ingestion module aligns values by array index. Open `src/ingestion/open_meteo.py`, response-to-DataFrame conversion.
2. **Why retries and timeouts?** To prevent indefinite hangs and retry transient service/network failures. Open `src/ingestion/open_meteo.py`, request/session logic.
3. **What is an outer join?** It preserves keys found in either source, identifying matched, NOAA-only and Open-Meteo-only dates. Open `src/integration/merge_sources.py`, merge operation.
4. **What does one-to-one validation mean?** Each city/date key appears at most once in each input, preventing accidental many-to-many row multiplication. Open `src/integration/merge_sources.py`, duplicate-key checks and merge validation.
5. **Why can NOAA and ERA5 disagree?** A station is a point measurement while ERA5 estimates conditions for a grid cell; local rain and microclimate effects can differ. Open `reports/integration_report.md` and `reports/integration_findings.md`.

### Person 3 — Scraping & Text
1. **How does BeautifulSoup extract tables?** It parses cached HTML into a navigable tree and locates climate tables by headers/structure. Open `src/ingestion/wikipedia_scraper.py`, table extraction helpers.
2. **How are Celsius and Fahrenheit separated?** The scraper identifies unit order in the label and parses paired values into metric and imperial columns. Open `src/ingestion/wikipedia_scraper.py`, `detect_units`, `parse_cell`, and conversion helpers.
3. **Why cache HTML?** To preserve evidence, avoid repeated requests, make reruns reproducible and enable offline processing. Open `data/raw/wikipedia/` and scraper cache-loading logic.
4. **What are footnotes?** Markers that qualify a table value; preserving them prevents contextual notes from being silently lost. Open `src/ingestion/wikipedia_scraper.py` and `data/interim/wikipedia_footnotes.csv`.
5. **How do text features work?** Rules and patterns identify climate descriptors, Köppen codes and temperature mentions from text. Open `src/features/text_features.py`, `text_features` and `koppen_code`.

### Person 4 — Cleaning
1. **Why divide NOAA values by 10?** Raw GHCN-Daily temperature and precipitation values use tenths of units. Open `src/cleaning/noaa_cleaning.py`, `parse_dly` (`raw / 10.0`), and compare `raw_value` with `value` in `data/interim/noaa_observations_long_accepted.csv`.
2. **Which quality flags are rejected?** Any non-blank GHCN quality flag (D, G, I and O occur): 41 values. Open `src/cleaning/noaa_cleaning.py`, `rebuild`, and `data/rejected/noaa_rejected_quality_records.csv`.
3. **How are missing values handled?** They remain NaN; no imputation and no conversion to zero rainfall. Open `src/cleaning/general_cleaning.py`, `clean_sources`, missingness changelog rows.
4. **How are duplicates detected?** By city/date/source, so same-day NOAA and ERA5 rows remain distinct. Open `src/cleaning/general_cleaning.py`, `clean_sources`, duplicate key section.
5. **Why preserve rejected rows?** For auditability and to explain every excluded record. Open `data/rejected/person4_rejected_records.csv` and the upstream NOAA rejection files.

### Person 5 — Dates & Transformation
1. **How are dates handled?** `normalise_dates` parses with errors coerced to missing, rejects invalid dates with a reason and writes valid ones as YYYY-MM-DD. Dates are local calendar days (`Africa/Cairo`); `local_day_start_utc` adds `date_utc_start`, the UTC instant at which each local day begins. Open `src/transformation/date_transform.py`.
2. **How are monthly averages calculated?** Group by city, source, year and month, then take the mean of non-null daily TMAX/TMIN. Open `src/transformation/climate_aggregation.py`, `aggregate`.
3. **How do we count hot days?** Count valid TMAX observations strictly greater than 40°C; missing TMAX values are excluded. Open `src/transformation/climate_aggregation.py`, `aggregate`, `hot` aggregation.
4. **Why compare with Wikipedia?** To compare a daily-data-derived monthly climatology with a published long-term monthly normal, while acknowledging they are different data products. Open `reports/visualization_notes.md` and Figure 3.
5. **How are figures generated?** With `DataFrame.plot` / `Series.plot` on data computed by the pipeline. Open `src/visualization/plots.py`, `plots`.

### Person 6 — Validation & Publishing
1. **What validation checks exist?** Schema, dates, city labels, temperature and rain bounds, TMIN/TMAX, date window, missing city-days, duplicate keys, raw reconciliation, years with too many missing days, merge cardinality, manifest hashes and required outputs. Open `src/validation/checks.py`, `validate`.
2. **How does the pipeline work?** `main` audits manifests, cleans inputs, transforms, plots, validates and logs. Open `src/pipeline.py`, `main`.
3. **How does offline execution work?** The pipeline runs offline: it verifies the raw manifest hashes, rebuilds the NOAA tables from the raw `.dly` files and the Open-Meteo table from the cached raw JSON, re-parses the cached Wikipedia HTML, then cleans, integrates, validates and draws the figures. Open `src/pipeline.py`, `main`.
4. **How does logging work?** Python logging writes UTC-marked timestamps and INFO/WARNING/ERROR messages to `logs/pipeline.log`. Open `src/utils/logging_config.py`, `logger`.
5. **How do we verify raw hashes?** Read each manifest path, compute SHA256 from bytes and compare with its recorded digest. Open `src/ingestion/provenance.py`, `digest` and `audit_manifests`, then `reports/provenance_audit.csv`.

## 4. Important facts to remember in the defense
- The final daily dataset preserves separate NOAA and Open-Meteo rows. Never say the two sources were averaged together.
- `matched` means a city/date key exists in both sources, not that all measurements are non-null.
- The `date` column is a local `Africa/Cairo` calendar date, not a UTC timestamp; `date_utc_start` is the UTC instant at which that local day begins (approximate for NOAA).
- Mansoura's Wikipedia table has no reference period, so it is compared with an assumed period (one validation warning).
- The daily >40°C count uses valid TMAX only.
- Mansoura has no selected NOAA station.
- The normal pipeline is offline and does not refresh sources.
- Be honest that station discovery lives in the notebook; the pipeline starts from the saved station selection.
