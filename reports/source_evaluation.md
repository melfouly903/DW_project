# Source evaluation

## 1. NOAA GHCN-Daily (downloaded files)
- **Reliability:** high. Official NOAA/NCEI station archive with a quality flag on every value.
- **Readability:** low. Fixed-width `.dly` lines with 31 day slots; station metadata is also fixed-width.
- **Cleanliness:** tenths of units, -9999 for missing, flagged values (D, G, I, O rejected here), long gaps. Rain is missing most often (see `noaa_missing_summary_by_station.csv`).
- **Longevity:** the archive is long-running, but single stations stop. The Cairo station (Helwan) ends in 1957.
- **Why chosen:** real station measurements. Limits: Luxor's station is about 58 km from the city; Mansoura has none.
- **Files:** `data/raw/noaa_daily/`, `data/raw/noaa_reference/`, `data/raw/MANIFEST.csv`.

## 2. Open-Meteo Historical Weather API (API)
- **Reliability:** medium to high. ERA5 reanalysis (`models=era5`, about 25 km grid): modelled values, not station measurements.
- **Readability:** high. JSON with parallel lists aligned to `daily.time`.
- **Cleanliness:** every requested city-day is present; a few rain values are null. Daily rain agrees poorly with stations.
- **Longevity:** maintained public service; cached JSON makes this project independent of later changes. Data licence CC BY 4.0.
- **Why chosen:** continuous 1940–2025 series for all six cities, including Mansoura.
- **Request:** `https://archive-api.open-meteo.com/v1/archive`, `temperature_2m_max`, `temperature_2m_min`, `precipitation_sum`, timezone `Africa/Cairo`, retries with backoff. Full URLs are in `data/raw/open_meteo/MANIFEST_open_meteo.csv`.
- **Coordinates:** NOAA station coordinates for five cities, city centre for Mansoura.

## 3. Wikipedia climate tables (scraped web pages)
- **Reliability:** medium. A secondary copy of other sources, named under each table (`data/interim/wikipedia_table_sources.csv`); anyone can edit the page.
- **Readability:** medium for code. Two units in one cell ("31.0 (87.8)"), footnotes, Unicode minus, changing unit order.
- **Cleanliness:** monthly extremes sit next to daily means with similar labels; one table has no reference period.
- **Longevity:** pages persist but tables change. Cached HTML, revision id and SHA-256 are stored.
- **Why chosen:** published long-term monthly averages to compare against. They are not part of the daily dataset.
- **Ethics:** robots.txt check, descriptive User-Agent with contact e-mail, delay of at least 1 second, cache.
