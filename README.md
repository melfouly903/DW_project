# Project 3 — Egyptian Cities Climate History

## 1. Question
How have daily temperature, rain and extreme heat varied in Cairo, Alexandria, Aswan, Hurghada, Luxor and Mansoura,
and how well do station data, reanalysis data and published monthly averages agree?

## 2. Sources
Details for each source are in [reports/source_evaluation.md](reports/source_evaluation.md).

| Source | Type | Contains | Main defects |
|---|---|---|---|
| NOAA GHCN-Daily | downloaded files | station TMAX, TMIN, rain for five cities | fixed-width, tenths of units, quality flags, long gaps |
| Open-Meteo Historical Weather | API | ERA5 daily values for six cities, 1940–2025 | modelled grid values, a few empty rain values |
| Wikipedia climate tables | scraped pages | long-term monthly averages | two units per cell, footnotes, mixed table definitions |

## 3. How to run
Python 3.14 was used for testing. From the project folder, in Windows PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m src.pipeline
python -m streamlit run app.py
```

No API key is needed. Installing packages needs internet; the pipeline itself runs offline from `data/raw/`. The Streamlit dashboard provides climate exploration, source comparison, quality profiling, integration reconciliation, validation/provenance, figures, logs and downloads. On Windows, `run_project.bat` rebuilds the offline pipeline and then starts the dashboard; `run_dashboard.bat` starts the dashboard without rebuilding. See `DASHBOARD_GUIDE.md`.
It first checks the raw files against the manifest hashes and stops if one has changed. Exit code 0 means no
ERROR-level check failed. Tests: `python -m unittest discover -s tests`.

Folders: `data/raw` (untouched snapshots), `data/interim` (cleaned per source), `data/rejected`, `data/final`
(published data and dictionary), `reports`, `logs`.

## 4. Row counts
Raw = rejected + kept. From [reports/row_reconciliation.csv](reports/row_reconciliation.csv):

| Source | Unit | Raw | Rejected | Kept |
|---|---|---:|---:|---:|
| NOAA | daily values (non-missing) | 173,293 | 41 | 173,252 |
| NOAA | city-days | 75,584 | 4 | 75,580 |
| Open-Meteo | city-days | 188,472 | 0 | 188,472 |
| Wikipedia (comparison only) | table cells | 975 | 0 | 975 |

The 41 rejected NOAA values leave 4 city-days with no accepted value, so those days have no row.

**Final dataset:** `data/final/egyptian_cities_climate_history.csv` has **264,052 rows and 13 columns**
(75,580 NOAA + 188,472 Open-Meteo), one row per city, date and source. Columns are described in
`data/final/data_dictionary.csv`. The NOAA/Open-Meteo merge gives **201,802** city/date keys:
**62,250** matched, **13,330** NOAA only, **126,222** Open-Meteo only.

## 5. Key cleaning decisions
1. **Divide raw NOAA values by 10 once**, because GHCN stores temperature and rain in tenths.
2. **Reject any value with a non-blank quality flag**, because it failed one of NOAA's checks.
3. **Never fill missing values.** An absent rain reading is not zero rain, and a gap is not an average day.
4. **Keep both sources as separate rows** with a `source` column: a station and a grid cell measure different things.
5. **Reject TMIN above TMAX and temperatures outside the limits in `config.yaml`** (none in this run).
6. **Flag a year as incomplete when more than 20% of its days are missing**, and leave a period with no rain readings empty.
7. **Keep "Mean maximum/minimum" apart from "Mean daily maximum/minimum"**: the first is a monthly extreme.
8. **Give Mansoura no NOAA station** rather than relabel another city's station.
9. **Reject rows whose date does not parse, and state the time zone.** Dates are local calendar days (`Africa/Cairo`); `date_utc_start` gives the UTC instant at which each local day begins (exact for Open-Meteo, approximate for NOAA).

No fuzzy matching is used: the sources join on fixed city names and exact dates.

## 6. Figures
Findings are computed by the pipeline; images are in [reports/visualization_notes.md](reports/visualization_notes.md).

1. **Yearly average TMAX by city:** ERA5 means for 1991–2020 minus 1940–1969 range from -0.11 °C (Mansoura) to +0.86 °C (Aswan).
2. **Days above 40 °C:** Aswan averaged 53.8 a year in 1940–1969 and 83.9 in 1996–2025; Cairo 6.1 and 6.7.
3. **Cairo vs Wikipedia:** monthly means differ by 0.80 °C on average over 1991–2020, at most 1.26 °C (July).
4. **Missing values before and after:** almost unchanged (rain 12.17%, TMIN 4.57%, TMAX 3.51% after), since nothing is imputed.
5. **TMAX before and after:** 25 values were removed and the highest value fell from 52.0 to 49.6 °C.
6. **Merge results:** most keys are Open-Meteo only, because it covers more years and all six cities.

## 7. Limitations
- A NOAA station is a point; ERA5 is a grid cell of about 25 km. A difference does not show which is wrong.
- The figures describe these data; they are not a statistical test of climate trends.
- Station coverage differs: Cairo (Helwan) ends in 1957, so it has no NOAA data for the Wikipedia period.
- NOAA rain is very incomplete at some stations, especially Luxor. Check the missing-day flags before using yearly totals.
- NOAA has Luxor rows into December 2026, while Open-Meteo ends on 31 December 2025.
- `date` is a local calendar date, not a UTC timestamp. `date_utc_start` is derived from it; for NOAA the station's own day boundary may differ by hours.
- Mansoura's Wikipedia table states no reference period, so its comparison uses an assumed 1991–2020 period (validation warning, listed in `reports/wikipedia_validation_failures.csv`).
- Station discovery and NOAA download code are in `NOAA_Station_Discovery_Corrected.ipynb`, not in the pipeline.

## 8. Team roles
Code is split by stage: `src/ingestion`, `cleaning`, `transformation`, `integration`, `validation`, `visualization`, `features`; `src/pipeline.py` only orchestrates and `src/utils/settings.py` reads `config.yaml`.

| Member (full name) | Role | Files owned |
|---|---|---|
| [Ammur] (Person 1) | Files and profiling | discovery notebook, `data/raw/`, `reports/source_evaluation.md`, `reports/data_quality_report.md`, `src/ingestion/provenance.py` |
| [Elfouly] (Person 2) | API and integration | `src/ingestion/open_meteo.py`, `src/integration/merge_sources.py`, `src/integration/report.py`, `src/validation/validate_integration.py` |
| [Salma] (Person 3) | Scraping and text | `src/ingestion/wikipedia_scraper.py`, `src/features/text_features.py`, `src/integration/compare_wikipedia.py`, `src/validation/validate_wikipedia.py` |
| [Mohsen] (Person 4) | Cleaning | `src/cleaning/noaa_cleaning.py`, `src/cleaning/general_cleaning.py`, `reports/cleaning_changelog.csv` |
| [Mohamed Ashraf] (Person 5) | Dates, transformation, figures | `src/transformation/` (`date_transform.py`, `climate_aggregation.py`, `transform.py`), `src/visualization/plots.py`, `reports/visualization_notes.md` |
| [Rahma] (Person 6) | Validation and publishing | `src/validation/checks.py`, `src/validation/quality_report.py`, `src/pipeline.py`, `src/utils/`, `config.yaml`, `schedule.md`, `README.md`, `data/final/` |
