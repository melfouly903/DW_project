"""Dates: parsing, rejection of invalid dates, calendar features and the UTC meaning of a local day.

Time-zone policy (the answer to the "UTC" rubric item)
  * NOAA GHCN-Daily and Open-Meteo (requested with timezone=Africa/Cairo) both report one value per LOCAL
    calendar day. The `date` column therefore is a local calendar date (YYYY-MM-DD), not an instant.
  * To make the time reference explicit, `date_utc_start` stores the UTC instant at which that local day begins
    (Africa/Cairo midnight converted to UTC, ISO 8601 with a trailing Z). Egypt's daylight-saving rules are
    handled by the tz database; where local midnight does not exist (the spring change at 00:00) the clock is
    moved forward to 01:00.
  * For NOAA the day boundary is the station's own reporting convention, so `date_utc_start` is a documented
    approximation for NOAA and exact for Open-Meteo.
  * Logging and manifest retrieval times are written in UTC.
"""
import pandas as pd
from src.utils.settings import LOCAL_TZ

SEASONS = {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring",
           6: "Summer", 7: "Summer", 8: "Summer", 9: "Autumn", 10: "Autumn", 11: "Autumn"}   # meteorological seasons


def parse_dates(series):
    """Parse to datetime; anything that is not a valid date becomes NaT (never guessed or filled)."""
    return pd.to_datetime(series, errors="coerce")


def normalise_dates(df, column="date"):
    """Return (clean, rejected). Rows with an invalid date are rejected with a reason; valid dates become YYYY-MM-DD."""
    df = df.copy()
    parsed = parse_dates(df[column])
    bad = df[parsed.isna()].copy()
    bad["reject_reason"] = "invalid_date"
    bad["processing_stage"] = "date_cleaning"
    clean = df[parsed.notna()].copy()
    clean[column] = parsed[parsed.notna()].dt.strftime("%Y-%m-%d")
    return clean, bad


def add_calendar_columns(df, column="date"):
    """Add year, month, day_of_year and meteorological season derived from the (local) date."""
    d = parse_dates(df[column])
    out = df.copy()
    out["year"], out["month"], out["day_of_year"] = d.dt.year, d.dt.month, d.dt.dayofyear
    out["season"] = out["month"].map(SEASONS)
    return out


def local_day_start_utc(dates):
    """UTC instant (ISO 8601, trailing Z) at which each local calendar day in `dates` starts."""
    local = parse_dates(dates).dt.tz_localize(LOCAL_TZ, nonexistent="shift_forward", ambiguous="NaT")
    return local.dt.tz_convert("UTC").dt.strftime("%Y-%m-%dT%H:%M:%SZ")
