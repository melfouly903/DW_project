"""Fetch Open-Meteo historical daily weather for the project cities (v2).

What changed compared with v1 :
  * the reanalysis model is requested explicitly (MODEL) and recorded;
  * NOAA cities are queried at their NOAA *station* coordinates (Mansoura has no
    station, so it uses the city-centre coordinates);
  * every city uses the same date window (FULL_START .. FULL_END);
  * the full request URL, parameters and download time are stored in a
    ``.meta.json`` file next to every raw JSON;
  * cache file names contain a hash of the request parameters, so changing the
    coordinates / variables / model can never silently reuse a stale cache;
  * the number of returned days is checked against the requested window.

Raw JSON responses are cached and never overwritten.
Re-running with --offline uses cached JSON only (no network).
"""
from __future__ import annotations
import argparse, hashlib, json, logging, time
from datetime import date, datetime, timezone
from pathlib import Path
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import yaml

ROOT = Path(__file__).resolve().parents[2]
OM_CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["open_meteo"]
API_URL = OM_CONFIG["endpoint"]          # endpoint, timeouts and retries come from config.yaml

# City-centre coordinates (used for Mansoura, and as fallback if no station file).
CITIES = {
    "Cairo": (30.0444, 31.2357),
    "Alexandria": (31.2001, 29.9187),
    "Aswan": (24.0889, 32.8998),
    "Hurghada": (27.2579, 33.8116),
    "Luxor": (25.6872, 32.6396),
    "Mansoura": (31.0409, 31.3785),
}
DAILY_VARS = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum"]

# Reanalysis product requested explicitly. Open-Meteo documents ERA5 as covering 1940 onwards.
MODEL = "era5"
# One common window for all cities (the API start is 1940).
FULL_START, FULL_END = "1940-01-01", "2025-12-31"

RAW_DIR = ROOT / "data/raw/open_meteo"
OUT_DIR = ROOT / "data/interim"
REPORT_DIR = ROOT / "reports"
SELECTION = REPORT_DIR / "final_noaa_station_selection.csv"
LOG = ROOT / "logs/pipeline.log"
MANIFEST = RAW_DIR / "MANIFEST_open_meteo.csv"


def setup_logging():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler()])


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def get_points() -> dict:
    """Return {city: (lat, lon, point_type)}.

    NOAA cities -> coordinates of the selected NOAA station (Person 1 selection file).
    Mansoura (no station) -> city centre.
    """
    points = {c: (lat, lon, "city_centre") for c, (lat, lon) in CITIES.items()}
    if not SELECTION.exists():
        logging.warning("%s not found: ALL cities fall back to city-centre coordinates "
                        "(the NOAA/Open-Meteo comparison will not be co-located).", SELECTION)
        return points
    selection = pd.read_csv(SELECTION)
    for _, row in selection.iterrows():
        city = str(row.get("city", "")).strip()
        if city in CITIES and pd.notna(row.get("latitude")) and pd.notna(row.get("longitude")):
            points[city] = (float(row["latitude"]), float(row["longitude"]), "noaa_station")
    return points


def date_windows() -> dict:
    """Same window for every city, so series lengths are comparable across cities."""
    return {city: (FULL_START, FULL_END) for city in CITIES}


def make_session():
    s = requests.Session()
    retry = Retry(total=OM_CONFIG["retries"], connect=OM_CONFIG["retries"], read=OM_CONFIG["retries"], backoff_factor=1.5,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=frozenset(["GET"]), respect_retry_after_header=True)
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter); s.mount("http://", adapter)
    s.headers.update({"User-Agent": "EgyptianCitiesClimateHistory/1.0 (student data-wrangling project)"})
    return s


def build_params(lat: float, lon: float, start: str, end: str) -> dict:
    return {"latitude": round(lat, 4), "longitude": round(lon, 4), "start_date": start, "end_date": end,
            "daily": ",".join(DAILY_VARS), "timezone": "Africa/Cairo", "temperature_unit": "celsius",
            "precipitation_unit": "mm", "models": MODEL}


def request_key(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode("utf-8")).hexdigest()[:8]


def pick_series(daily: dict, api_col: str):
    """Plain variable name, or the name with a model suffix (used by some responses)."""
    for key in (api_col, f"{api_col}_{MODEL}"):
        if key in daily:
            return daily[key]
    return None


def parse_payload(payload: dict, city: str, lat: float, lon: float, point_type: str,
                  start: str, end: str) -> pd.DataFrame:
    daily = payload.get("daily")
    if not isinstance(daily, dict) or "time" not in daily:
        raise ValueError(f"Open-Meteo response for {city} has no daily.time array")
    dates = daily["time"]
    expected = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if len(dates) != expected:
        raise ValueError(f"{city}: API returned {len(dates)} days but {expected} were requested "
                         f"({start}..{end})")
    mapping = {"temperature_2m_max": "tmax_c", "temperature_2m_min": "tmin_c", "precipitation_sum": "prcp_mm"}
    columns = {}
    for api_col, out_col in mapping.items():
        values = pick_series(daily, api_col)
        if values is None or len(values) != len(dates):
            raise ValueError(f"Invalid/missing parallel list {api_col} for {city}. "
                             f"Keys present: {sorted(daily.keys())}")
        columns[out_col] = values
    df = pd.DataFrame({"date": pd.to_datetime(dates, errors="coerce"), **columns})
    if df["date"].isna().any():
        raise ValueError(f"Invalid date values returned for {city}")
    df.insert(0, "city", city)
    df["latitude"] = lat; df["longitude"] = lon
    df["point_type"] = point_type
    df["model"] = MODEL
    df["source"] = "Open-Meteo"
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df[["city", "date", "tmax_c", "tmin_c", "prcp_mm", "latitude", "longitude",
               "point_type", "model", "source"]]


def fetch_city(session, city, point, start, end, offline=False):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    lat, lon, point_type = point
    params = build_params(lat, lon, start, end)
    stem = f"{city.lower()}_{MODEL}_{start}_{end}_{request_key(params)}"
    raw_path = RAW_DIR / f"{stem}.json"
    meta_path = RAW_DIR / f"{stem}.meta.json"
    if raw_path.exists():
        payload = json.loads(raw_path.read_text(encoding="utf-8"))
        logging.info("Using cached raw response: %s", raw_path.name)
    elif offline:
        raise FileNotFoundError(f"Offline mode: cached response missing: {raw_path}")
    else:
        response = session.get(API_URL, params=params, timeout=(OM_CONFIG["connect_timeout_seconds"], OM_CONFIG["timeout_seconds"]))
        response.raise_for_status()
        payload = response.json()
        # Validate BEFORE caching, so a bad/partial response is never stored as if it were good.
        parse_payload(payload, city, lat, lon, point_type, start, end)
        # Immutable cache: a new set of parameters gets a new file name, nothing is overwritten.
        raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        meta = {"city": city, "request_url": response.url, "params": params, "model": MODEL,
                "point_type": point_type, "http_status": response.status_code,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat()}
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        logging.info("Downloaded and cached %s (%s point)", city, point_type)
        time.sleep(1)
    df = parse_payload(payload, city, lat, lon, point_type, start, end)
    return df, raw_path, meta_path, payload


def rebuild_from_cache() -> pd.DataFrame:
    """Offline: raw JSON -> data/interim/open_meteo_daily.csv. Never touches raw files or the manifest."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    points, windows = get_points(), date_windows()
    frames = [fetch_city(None, city, points[city], *windows[city], offline=True)[0] for city in CITIES]
    result = pd.concat(frames, ignore_index=True).sort_values(["city", "date"])
    if result.duplicated(["city", "date"]).any():
        raise ValueError("Open-Meteo output contains duplicate city/date keys")
    result.to_csv(OUT_DIR / "open_meteo_daily.csv", index=False)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Use cached raw JSON only; do not call API")
    args = parser.parse_args()
    setup_logging(); OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.offline:
        print(f"Rebuilt {len(rebuild_from_cache())} rows from cached JSON")
        return
    points = get_points(); windows = date_windows(); session = make_session()
    frames, manifest = [], []
    for city in CITIES:
        start, end = windows[city]
        logging.info("Processing %s: %s to %s (%s point, model=%s)", city, start, end, points[city][2], MODEL)
        df, raw_path, meta_path, payload = fetch_city(session, city, points[city], start, end, args.offline)
        frames.append(df)
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        manifest.append({
            "file": raw_path.relative_to(ROOT).as_posix(),
            "request_url": meta.get("request_url", ""),
            "model": MODEL,
            "point_type": points[city][2],
            "requested_latitude": points[city][0], "requested_longitude": points[city][1],
            "grid_latitude": payload.get("latitude"), "grid_longitude": payload.get("longitude"),
            "grid_elevation_m": payload.get("elevation"),
            "retrieved_at_utc": meta.get("retrieved_at_utc", ""),
            "sha256": sha256(raw_path), "rows": len(df),
            "notes": f"city={city}; date_range={start}:{end}; cached_json"})
    result = pd.concat(frames, ignore_index=True).sort_values(["city", "date"])
    if result.duplicated(["city", "date"]).any():
        raise ValueError("Open-Meteo output contains duplicate city/date keys")
    result.to_csv(OUT_DIR / "open_meteo_daily.csv", index=False)
    pd.DataFrame(manifest).to_csv(MANIFEST, index=False)
    logging.info("Saved %s rows to %s", len(result), OUT_DIR / "open_meteo_daily.csv")
    print(result.groupby("city").agg(rows=("date", "size"), first_date=("date", "min"), last_date=("date", "max")))


if __name__ == "__main__":
    main()
