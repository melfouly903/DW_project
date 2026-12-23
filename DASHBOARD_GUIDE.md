# Streamlit Dashboard Guide

## Run

```bash
pip install -r requirements.txt
python -m src.pipeline
python -m streamlit run app.py
```

Windows shortcuts:
- `run_dashboard.bat`: opens the dashboard using the existing generated data.
- `run_project.bat`: rebuilds the complete offline pipeline from the saved raw snapshots, then starts the dashboard.

The Streamlit dashboard can also rebuild the pipeline with **Rebuild pipeline from saved raw data** in the sidebar. The rebuild is offline and checks the NOAA raw manifest before processing.

## Pages

1. **Overview** — project KPIs, city trends, distribution, source split and six pipeline stages.
2. **Climate Explorer** — filter by city/source, choose a date range and metric, and inspect daily/monthly/yearly values.
3. **Extreme Heat** — annual days above 40 °C, plus incomplete-coverage warnings.
4. **Source Comparison** — paired NOAA vs ERA5 statistics and cached Wikipedia monthly tables.
5. **Data Quality** — missingness, cleaning changelog, rejected rows and profiling report.
6. **Integration** — raw/rejected/kept reconciliation, NOAA station coverage and integration reports.
7. **Validation & Provenance** — validation results and SHA-256 verification of raw snapshots.
8. **Pipeline & Reports** — latest log, schedule, source evaluation, visualization findings and all six required figures.
9. **Downloads & Dictionary** — published CSVs and data dictionary.

The interactive filters affect climate views; audit and provenance pages intentionally show the complete project evidence.
