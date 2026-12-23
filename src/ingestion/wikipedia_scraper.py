"""Scrape the climate tables from the Wikipedia pages of the six project cities (Person 3).

What this script does
  1. Downloads (politely) one Wikipedia page per city and caches the raw HTML in
     data/raw/wikipedia/ - the page is downloaded once, later runs read the cache.
  2. Finds every "Climate data for ..." table on the page and parses it with
     BeautifulSoup (never regular expressions on raw HTML).
  3. Splits every cell such as "19.9 (67.8)" into the metric value (deg C, mm) and the
     imperial value (deg F, inches); the two are checked against each other.
  4. Keeps footnotes / source lines / special symbols instead of throwing them away.
  5. Writes tidy tables that can be compared with the monthly means of NOAA / Open-Meteo.

Ethical-scraping rules implemented here
  * identifying User-Agent with a contact line (edit CONTACT below);
  * robots.txt is fetched and every URL is checked with urllib.robotparser;
  * at least MIN_DELAY_SECONDS between two network requests (hard floor, cannot be lowered);
  * HTML cache: a page that is already cached is never requested again;
  * retries with back-off on 429/5xx, honouring Retry-After.

Outputs
  data/raw/wikipedia/<city>_<title>.html          untouched HTML
  data/raw/wikipedia/<city>_<title>.meta.json     URL, HTTP status, time, revision id, sha256
  data/raw/wikipedia/MANIFEST_wikipedia.csv       one row per page
  data/interim/wikipedia_climate_long.csv         one row per table cell (the audit trail)
  data/interim/wikipedia_table_notes.csv          source lines and footnotes of each table
  data/rejected/wikipedia_rejected_cells.csv      cells that could not be used, each with a reject_reason
  data/interim/wikipedia_climate_monthly.csv    one row per city/table/month (Jan..Dec)
  data/interim/wikipedia_climate_annual.csv     the "Year" column
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlsplit

import pandas as pd
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw/wikipedia"
INTERIM_DIR = ROOT / "data/interim"
REJECT_DIR = ROOT / "data/rejected"
OUT_DIR = ROOT / "data/interim"
LOG = ROOT / "logs/pipeline.log"
MANIFEST = RAW_DIR / "MANIFEST_wikipedia.csv"

BASE_URL = "https://en.wikipedia.org/wiki/"
CONTACT_PLACEHOLDER = "<put-your-email-here>"
CONTACT = os.environ.get("WIKI_CONTACT", f"student project, contact: {CONTACT_PLACEHOLDER}")
USER_AGENT = f"EgyptianCitiesClimateHistory/1.0 ({CONTACT}) python-requests"
MIN_DELAY_SECONDS = 1.0          # hard floor required by the task (>= 1 second between requests)

# city -> Wikipedia article title (Mansoura's article is called "Mansoura, Egypt")
PAGES = {
    "Cairo": "Cairo",
    "Alexandria": "Alexandria",
    "Aswan": "Aswan",
    "Hurghada": "Hurghada",
    "Luxor": "Luxor",
    "Mansoura": "Mansoura,_Egypt",
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# label (lower-case) -> canonical element.  ORDER MATTERS: first match wins.
ELEMENT_RULES = [
    # "Mean maximum/minimum" is the average monthly EXTREME, not the mean of the daily values.
    (r"^mean maximum", "monthly_extreme_max"),
    (r"^mean minimum", "monthly_extreme_min"),
    (r"record high", "record_high"),
    (r"record low", "record_low"),
    (r"percent possible sunshine|possible sunshine", "sunshine_pct"),
    (r"(average|mean).*(high|maximum)|daily maximum|mean maximum", "tmax_mean"),
    (r"(average|mean).*(low|minimum)|daily minimum|mean minimum", "tmin_mean"),
    (r"daily mean|average temperature|mean temperature", "tmean"),
    (r"(precipitation|rainfall|rain).*(days|day)|days with (rain|precipitation)", "prcp_days"),
    (r"precipitation|rainfall", "prcp"),
    (r"humidity", "rel_humidity"),
    (r"sunshine", "sunshine_hours"),
    (r"dew point", "dew_point"),
    (r"sea temperature|water temperature", "sea_temp"),
    (r"uv index|ultraviolet", "uv_index"),
    (r"wind", "wind"),
    (r"snow", "snow"),
    (r"cloud", "cloud_cover"),
]
TEMPERATURE_ELEMENTS = {"monthly_extreme_max", "monthly_extreme_min", "record_high", "record_low", "tmax_mean", "tmin_mean", "tmean", "dew_point", "sea_temp"}


# ----------------------------------------------------------------------------- logging / http
def setup_logging():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler()])


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PoliteClient:
    """requests wrapper: robots.txt check + minimum delay between requests + retries."""

    def __init__(self, base_url: str, delay: float):
        self.delay = max(float(delay), MIN_DELAY_SECONDS)
        self.session = requests.Session()
        retry = Retry(total=5, connect=5, read=5, backoff_factor=2.0,
                      status_forcelist=[429, 500, 502, 503, 504],
                      allowed_methods=frozenset(["GET"]), respect_retry_after_header=True)
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        parts = urlsplit(base_url)
        self.robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
        self.robots = None
        self._last_request = 0.0

    def _wait(self):
        remaining = self.delay - (time.monotonic() - self._last_request)
        if remaining > 0:
            time.sleep(remaining)

    def load_robots(self):
        rp = robotparser.RobotFileParser()
        self._wait()
        try:
            resp = self.session.get(self.robots_url, timeout=(10, 30))
            self._last_request = time.monotonic()
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
            elif resp.status_code in (401, 403):
                rp.disallow_all = True          # robots.txt says "keep out"
            else:
                rp.allow_all = True             # no robots.txt: nothing is forbidden
        except requests.RequestException as exc:
            raise RuntimeError(f"Could not read robots.txt ({self.robots_url}): {exc}. "
                               "Not scraping without it.") from exc
        self.robots = rp
        logging.info("robots.txt loaded from %s", self.robots_url)

    def allowed(self, url: str) -> bool:
        return self.robots is not None and self.robots.can_fetch(USER_AGENT, url)

    def get(self, url: str) -> requests.Response:
        if not self.allowed(url):
            raise PermissionError(f"robots.txt does not allow fetching {url}")
        self._wait()
        resp = self.session.get(url, timeout=(10, 60))
        self._last_request = time.monotonic()
        resp.raise_for_status()
        return resp


# ----------------------------------------------------------------------------- download + cache
def page_stem(city: str, title: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_").lower()
    return f"{city.lower()}_{safe}"


def revision_id(html: str):
    """Wikipedia embeds the revision id in the page; recording it makes the scrape reproducible."""
    m = re.search(r'"wgRevisionId"\s*:\s*(\d+)', html) or re.search(r'oldid=(\d+)', html)
    return int(m.group(1)) if m else None


def get_page(client, city, title, base_url, offline, refresh=False):
    """Return (html, html_path, meta). Cached HTML is reused; --refresh forces a new download.

    The page is stored as the exact bytes received (no newline translation), and the SHA-256 is
    computed on those bytes, so the manifest hash always matches the file on disk (Windows too).
    """
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stem = page_stem(city, title)
    html_path, meta_path = RAW_DIR / f"{stem}.html", RAW_DIR / f"{stem}.meta.json"
    url = base_url + title
    if html_path.exists() and not refresh:
        raw = html_path.read_bytes()
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"url": url}
        meta["sha256_on_disk"] = sha256_bytes(raw)
        if meta.get("sha256") and meta["sha256"] != meta["sha256_on_disk"]:
            logging.error("%s: cached HTML does not match the hash in %s - the raw file was modified!",
                          city, meta_path.name)
        logging.info("Using cached HTML: %s", html_path.name)
        return raw.decode("utf-8"), html_path, meta
    if offline:
        raise FileNotFoundError(f"Offline mode: cached HTML missing: {html_path}")
    resp = client.get(url)
    raw = resp.content
    html = raw.decode("utf-8", errors="replace")
    if "Climate data for" not in html:
        logging.warning("%s: downloaded page has no 'Climate data for' table (check the title)", city)
    html_path.write_bytes(raw)
    meta = {"city": city, "title": title, "url": url, "final_url": resp.url, "http_status": resp.status_code,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "revision_id": revision_id(html),
            "sha256": sha256_bytes(raw), "bytes": len(raw), "user_agent": USER_AGENT}
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    meta["sha256_on_disk"] = meta["sha256"]
    logging.info("Downloaded %s (%d bytes, revision %s)", url, len(raw), meta["revision_id"])
    return html, html_path, meta


# ----------------------------------------------------------------------------- cell parsing
_NUM = r"[-+]?\d+(?:\.\d+)?"
_CELL_RE = re.compile(rf"^\s*(?P<a>{_NUM})\s*(?:\(\s*(?P<b>{_NUM})\s*\))?\s*$")
_MISSING = {"", "-", "--", "—", "–", "n/a", "na", "nan", "none", "?"}
_SYMBOLS = "*†‡§¶#"


def normalise_text(text: str) -> str:
    text = text.replace("\u2212", "-").replace("\u2012", "-")      # real minus sign -> '-'
    text = text.replace("\xa0", " ").replace("\u2009", " ").replace("\u200a", " ").replace("\u202f", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_cell(raw: str) -> dict:
    """'19.9 (67.8)' -> first=19.9, second=67.8.  Anything odd gets a flag, never a silent guess."""
    text = normalise_text(raw)
    out = {"first": math.nan, "second": math.nan, "flag": "", "symbols": ""}
    syms = "".join(ch for ch in text if ch in _SYMBOLS)
    if syms:
        out["symbols"] = syms
        text = normalise_text("".join(ch for ch in text if ch not in _SYMBOLS))
    text = text.replace(",", "") if re.fullmatch(r"[\d,]+(\.\d+)?( \(.*\))?", text) else text
    low = text.lower()
    if low in _MISSING:
        out["flag"] = "missing"
        return out
    if low in {"trace", "tr", "t"}:
        out["flag"] = "trace"           # < measurable amount; the caller decides (precipitation -> 0.0)
        return out
    m = _CELL_RE.match(text)
    if m:
        out["first"] = float(m.group("a"))
        if m.group("b") is not None:
            out["second"] = float(m.group("b"))
        return out
    m = re.match(rf"^<\s*({_NUM})", text)
    if m:
        out["first"], out["flag"] = float(m.group(1)), "less_than"
        return out
    out["flag"] = "unparsed"
    return out


def detect_units(label: str) -> list:
    """Units in the order they appear in the row label, e.g. 'Record high °C (°F)' -> ['C', 'F'].

    A threshold in brackets such as 'Average precipitation days (≥ 0.1 mm)' is NOT a unit of the
    values, so brackets that start with a comparison sign are removed first.
    """
    label = re.sub(r"\(\s*[≥≤<>]=?[^)]*\)", " ", label)
    tokens = re.findall(r"°\s*([CF])\b|(?<![\w])(mm|inches|inch|in|cm|hours|hrs|days|km/h|mph)(?![\w])|(%)", label)
    units = []
    for deg, other, pct in tokens:
        if deg:
            units.append(deg)
        elif pct:
            units.append("%")
        else:
            units.append({"inch": "in", "inches": "in", "hrs": "hours"}.get(other, other))
    return units


def classify_label(label: str) -> str:
    low = label.lower()
    for pattern, element in ELEMENT_RULES:
        if re.search(pattern, low):
            return element
    return "other"


def c_from_f(f: float) -> float:
    return (f - 32.0) * 5.0 / 9.0


def split_metric_imperial(element: str, units: list, first: float, second: float):
    """Return dict(metric, metric_unit, imperial, imperial_unit, converted, mismatch)."""
    ELEMENT_UNIT = {"prcp_days": "days", "rel_humidity": "%", "sunshine_hours": "hours", "sunshine_pct": "%",
                    "uv_index": "", "cloud_cover": ""}
    if element in ELEMENT_UNIT:          # single-unit elements: never look for an imperial twin
        return {"metric": first, "metric_unit": ELEMENT_UNIT[element], "imperial": math.nan,
                "imperial_unit": "", "converted": False, "mismatch": False}
    values = [first, second]
    by_unit = {}
    for unit, val in zip(units, values):
        by_unit.setdefault(unit, val)
    res = {"metric": math.nan, "metric_unit": "", "imperial": math.nan, "imperial_unit": "",
           "converted": False, "mismatch": False}
    if "C" in by_unit or "F" in by_unit:
        res["metric_unit"], res["imperial_unit"] = "C", "F"
        c, f = by_unit.get("C", math.nan), by_unit.get("F", math.nan)
        if not math.isnan(f):
            res["imperial"] = f
        if not math.isnan(c):
            res["metric"] = c
            if not math.isnan(f) and abs(c_from_f(f) - c) > 0.6:
                res["mismatch"] = True
        elif not math.isnan(f):                       # only Fahrenheit is given -> convert, and say so
            res["metric"], res["converted"] = round(c_from_f(f), 2), True
    elif "mm" in by_unit or "in" in by_unit:
        res["metric_unit"], res["imperial_unit"] = "mm", "in"
        mm, inch = by_unit.get("mm", math.nan), by_unit.get("in", math.nan)
        if not math.isnan(inch):
            res["imperial"] = inch
        if not math.isnan(mm):
            res["metric"] = mm
            if not math.isnan(inch) and abs(inch * 25.4 - mm) > 1.3:
                res["mismatch"] = True
        elif not math.isnan(inch):
            res["metric"], res["converted"] = round(inch * 25.4, 1), True
    else:
        # humidity %, sunshine hours, days: single unit, no imperial twin
        res["metric_unit"] = units[0] if units else ""
        res["metric"] = first
    return res


# ----------------------------------------------------------------------------- table parsing
def strip_refs(node) -> list:
    """Remove <sup class=reference> from a node (in place) and return the footnote targets found."""
    targets = []
    for sup in node.find_all("sup", class_="reference"):
        a = sup.find("a")
        targets.append((a.get("href", "").lstrip("#") if a else "", sup.get_text(strip=True)))
        sup.decompose()
    for sup in node.find_all("sup"):          # leftover [citation needed], [a] ... markers
        txt = sup.get_text(strip=True)
        if re.fullmatch(r"\[[^\]]*\]", txt):
            targets.append(("", txt))
            sup.decompose()
    return targets


def parse_title(title: str) -> dict:
    """'Climate data for Cairo (Cairo International Airport) 1991–2020, extremes 1882–present'."""
    info = {"place": "", "period_start": None, "period_end": None, "extremes_start": None, "extremes_end": ""}
    m = re.search(r"Climate data for\s+(.*)", title, flags=re.I)
    body = m.group(1) if m else title
    info["place"] = body
    ext = re.search(r"extremes?\s+(\d{4})\s*[–-]\s*(\d{4}|present)", body, flags=re.I)
    if ext:
        info["extremes_start"], info["extremes_end"] = int(ext.group(1)), ext.group(2)
        body = body[:ext.start()]
    per = re.search(r"(\d{4})\s*[–-]\s*(\d{4})", body)
    if per:
        info["period_start"], info["period_end"] = int(per.group(1)), int(per.group(2))
    return info


def parse_climate_tables(soup: BeautifulSoup) -> list:
    """Return one dict per climate table: title info, rows (list of dict) and notes."""
    tables = []
    for idx, table in enumerate(soup.find_all("table")):
        text_head = table.get_text(" ", strip=True)[:400]
        if "Climate data for" not in text_head and "Weather data for" not in text_head:
            continue
        rows = table.find_all("tr")
        title, header_idx, col_months = "", None, []
        cap = table.find("caption")
        if cap is not None and re.match(r"\s*(Climate|Weather) data for", cap.get_text(" ", strip=True)):
            title = normalise_text(cap.get_text(" ", strip=True))
        for r_i, tr in enumerate(rows):
            cells = tr.find_all(["th", "td"])
            texts = [normalise_text(c.get_text(" ", strip=True)) for c in cells]
            if not title and any(t.startswith(("Climate data for", "Weather data for")) for t in texts):
                title = next(t for t in texts if t.startswith(("Climate data for", "Weather data for")))
            if texts and texts[0] == "Month" and "Jan" in texts and "Dec" in texts:
                header_idx, col_months = r_i, texts[1:]
                break
        if header_idx is None:
            logging.warning("A climate table without a 'Month' header row was skipped")
            continue
        tinfo = parse_title(title)
        parsed_rows, notes = [], []
        for tr in rows[header_idx + 1:]:
            cells = tr.find_all(["th", "td"])
            if not cells:
                continue
            # a single wide cell = "Source: ..." line or a table note, not a data row
            if len(cells) == 1 or (len(cells) < len(col_months) and int(cells[0].get("colspan", 1) or 1) > 3):
                cell = cells[0]
                targets = strip_refs(cell)
                notes.append({"kind": "source_line" if re.match(r"\s*(source|sources|note)", cell.get_text(" ", strip=True), re.I)
                              else "table_note",
                              "text": normalise_text(cell.get_text(" ", strip=True)), "targets": targets})
                continue
            label_cell, value_cells = cells[0], cells[1:]
            label_targets = strip_refs(label_cell)
            label = normalise_text(label_cell.get_text(" ", strip=True))
            if len(value_cells) != len(col_months):
                notes.append({"kind": "skipped_row", "text": f"{label}: {len(value_cells)} cells, "
                              f"expected {len(col_months)}", "targets": []})
                continue
            cell_data = []
            for month, cell in zip(col_months, value_cells):
                targets = strip_refs(cell)
                cell_data.append({"month": month, "raw": normalise_text(cell.get_text(" ", strip=True)),
                                  "targets": targets})
            parsed_rows.append({"label": label, "label_targets": label_targets, "cells": cell_data})
        tables.append({"table_index": len(tables), "dom_index": idx, "title": title, **tinfo,
                       "months": col_months, "rows": parsed_rows, "notes": notes})
    return tables


def reference_texts(soup: BeautifulSoup) -> dict:
    """Map footnote id (cite_note-...) -> reference text."""
    refs = {}
    for li in soup.select("ol.references > li, ol.references li"):
        if li.get("id"):
            span = li.find("span", class_="reference-text") or li
            refs[li["id"]] = normalise_text(span.get_text(" ", strip=True))
    return refs


# ----------------------------------------------------------------------------- tidy tables
def tables_to_frames(city: str, tables: list, refs: dict, meta: dict):
    long_rows, note_rows = [], []
    url, retrieved = meta.get("url", ""), meta.get("retrieved_at_utc", "")
    for t in tables:
        for note in t["notes"]:
            targets = note["targets"] or [("", "")]
            for target, marker in targets:
                note_rows.append({"city": city, "table_index": t["table_index"], "kind": note["kind"],
                                  "marker": marker, "footnote_id": target, "text": note["text"],
                                  "reference_text": refs.get(target, "")})
        for row in t["rows"]:
            element = classify_label(row["label"])
            units = detect_units(row["label"])
            for target, marker in row["label_targets"]:
                note_rows.append({"city": city, "table_index": t["table_index"], "kind": "row_label_footnote",
                                  "marker": marker, "footnote_id": target, "text": row["label"],
                                  "reference_text": refs.get(target, "")})
            for cell in row["cells"]:
                parsed = parse_cell(cell["raw"])
                if parsed["flag"] == "trace" and element == "prcp":
                    parsed["first"] = parsed["second"] = 0.0     # trace rainfall counted as 0.0 mm, still flagged
                split = split_metric_imperial(element, units, parsed["first"], parsed["second"])
                flags = [f for f in (parsed["flag"],) if f]
                if split["converted"]:
                    flags.append("converted_from_imperial")
                if split["mismatch"]:
                    flags.append("metric_imperial_mismatch")
                if parsed["symbols"]:
                    flags.append("has_symbol")
                if cell["targets"]:
                    flags.append("has_footnote")
                    for target, marker in cell["targets"]:
                        note_rows.append({"city": city, "table_index": t["table_index"], "kind": "cell_footnote",
                                          "marker": marker, "footnote_id": target,
                                          "text": f"{row['label']} / {cell['month']}",
                                          "reference_text": refs.get(target, "")})
                long_rows.append({
                    "city": city, "table_index": t["table_index"], "table_title": t["title"],
                    "period_start": t["period_start"], "period_end": t["period_end"],
                    "extremes_start": t["extremes_start"], "row_label": row["label"], "element": element,
                    "month": cell["month"], "raw_text": cell["raw"],
                    "value_metric": split["metric"], "metric_unit": split["metric_unit"],
                    "value_imperial": split["imperial"], "imperial_unit": split["imperial_unit"],
                    "symbols": parsed["symbols"], "cell_flags": ";".join(flags),
                    "source": "Wikipedia", "page_url": url, "retrieved_at_utc": retrieved})
    return pd.DataFrame(long_rows), pd.DataFrame(note_rows)


def choose_primary_tables(long_df: pd.DataFrame) -> pd.DataFrame:
    """Mark ONE table per city as primary for the comparison: it must contain tmax and tmin;
    among those prefer the most recent reference period, then the first table on the page."""
    if long_df.empty:
        return long_df.assign(is_primary_table=pd.Series(dtype=bool))
    long_df = long_df.copy()
    long_df["is_primary_table"] = False
    for city, g in long_df.groupby("city"):
        info = []
        for tidx, tg in g.groupby("table_index"):
            has = {"tmax_mean", "tmin_mean"} <= set(tg["element"])
            end = tg["period_end"].dropna().max() if tg["period_end"].notna().any() else -1
            info.append((has, end, -tidx, tidx))
        info.sort(reverse=True)
        long_df.loc[(long_df["city"] == city) & (long_df["table_index"] == info[0][3]), "is_primary_table"] = True
    return long_df


WIDE_COLUMNS = {"tmax_mean": "wiki_tmax_mean_c", "tmin_mean": "wiki_tmin_mean_c", "tmean": "wiki_tmean_c",
                "prcp": "wiki_prcp_mm", "prcp_days": "wiki_prcp_days", "record_high": "wiki_record_high_c",
                "record_low": "wiki_record_low_c", "rel_humidity": "wiki_rel_humidity_pct",
                "sunshine_hours": "wiki_sunshine_hours"}


def build_monthly_annual(long_df: pd.DataFrame):
    """Wide tables: one row per city/table/month, one column per element (metric unit).

    Returns (monthly, annual, duplicates). `duplicates` are cells dropped because the same element
    appeared twice in one table (the first one is kept); they are saved to data/rejected.
    """
    keep = long_df[long_df["element"] != "other"].copy()
    keep["column"] = keep["element"].map(lambda e: WIDE_COLUMNS.get(e, f"wiki_{e}"))
    key = ["city", "table_index", "month", "column"]
    dup_mask = keep.duplicated(key, keep="first")
    duplicates = keep[dup_mask].copy()
    keep = keep[~dup_mask]
    wide = keep.pivot(index=["city", "table_index", "month"], columns="column", values="value_metric").reset_index()
    wide.columns.name = None
    meta_cols = ["city", "table_index", "table_title", "period_start", "period_end", "is_primary_table"]
    table_meta = long_df[meta_cols].drop_duplicates(["city", "table_index"])
    wide = table_meta.merge(wide, on=["city", "table_index"], how="right")
    wide["period_start"] = wide["period_start"].astype("Int64")
    wide["period_end"] = wide["period_end"].astype("Int64")
    monthly = wide[wide["month"].isin(MONTHS)].copy()
    monthly.insert(6, "month_num", monthly["month"].map({m: i + 1 for i, m in enumerate(MONTHS)}).astype(int))
    monthly = monthly.sort_values(["city", "table_index", "month_num"]).reset_index(drop=True)
    annual = wide[~wide["month"].isin(MONTHS)].copy().rename(columns={"month": "column_name"})
    return monthly, annual.reset_index(drop=True), duplicates


def rejected_cells(long_df: pd.DataFrame, duplicates: pd.DataFrame) -> pd.DataFrame:
    """Every cell that cannot be used as a number, with the reason. Nothing is silently dropped."""
    flags = long_df["cell_flags"].fillna("")
    parts = []
    for flag, reason in [("unparsed", "unparsed_text"), ("metric_imperial_mismatch", "metric_and_imperial_disagree"),
                         ("missing", "empty_cell")]:
        sub = long_df[flags.str.contains(flag)].copy()
        sub["reject_reason"] = reason
        parts.append(sub)
    if not duplicates.empty:
        dup = duplicates.copy()
        dup["reject_reason"] = "duplicate_element_in_table"
        parts.append(dup)
    cols = ["city", "table_index", "row_label", "element", "month", "raw_text", "cell_flags", "reject_reason"]
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=cols)
    return out[[c for c in cols if c in out.columns]]


# ----------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="use cached HTML only; no network at all")
    ap.add_argument("--refresh", action="store_true", help="download again even if the HTML is cached")
    ap.add_argument("--delay", type=float, default=2.0, help=f"seconds between requests (min {MIN_DELAY_SECONDS})")
    ap.add_argument("--base-url", default=BASE_URL, help="override only for tests (local server)")
    ap.add_argument("--cities", nargs="*", default=list(PAGES), help="subset of cities")
    ap.add_argument("--contact", default=None, help="your e-mail, written into the User-Agent (or set WIKI_CONTACT)")
    args = ap.parse_args(argv)
    global CONTACT, USER_AGENT
    if args.contact:
        CONTACT = f"student project, contact: {args.contact}"
        USER_AGENT = f"EgyptianCitiesClimateHistory/1.0 ({CONTACT}) python-requests"
    setup_logging()
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REJECT_DIR.mkdir(parents=True, exist_ok=True)

    client = None
    needs_download = args.refresh or any(
        not (RAW_DIR / f"{page_stem(c, PAGES[c])}.html").exists() for c in args.cities)
    if not args.offline and needs_download and CONTACT_PLACEHOLDER in USER_AGENT:
        raise SystemExit("A descriptive User-Agent with a contact e-mail is required before downloading.\n"
                         "Run again with:  python src/ingestion/wikipedia_scraper.py --contact you@university.edu")
    if not args.offline:
        client = PoliteClient(args.base_url, args.delay)
        if any(not (RAW_DIR / f"{page_stem(c, PAGES[c])}.html").exists() for c in args.cities) or args.refresh:
            client.load_robots()

    long_frames, note_frames, manifest = [], [], []
    for city in args.cities:
        title = PAGES[city]
        html, html_path, meta = get_page(client, city, title, args.base_url, args.offline, args.refresh)
        soup = BeautifulSoup(html, "lxml")
        tables = parse_climate_tables(soup)
        if not tables:
            logging.error("%s: no climate table found on the page", city)
        refs = reference_texts(soup)
        long_df, notes_df = tables_to_frames(city, tables, refs, meta)
        long_frames.append(long_df)
        note_frames.append(notes_df)
        manifest.append({"city": city, "title": title, "file": html_path.relative_to(ROOT).as_posix(),
                         "url": meta.get("url", ""), "revision_id": meta.get("revision_id", ""),
                         "retrieved_at_utc": meta.get("retrieved_at_utc", ""),
                         "sha256": meta.get("sha256_on_disk") or sha256_bytes(html_path.read_bytes()),
                         "bytes": html_path.stat().st_size, "climate_tables_found": len(tables),
                         "cells_parsed": len(long_df)})
        logging.info("%s: %d climate table(s), %d cells", city, len(tables), len(long_df))

    long_all = pd.concat([f for f in long_frames if not f.empty], ignore_index=True) if any(
        not f.empty for f in long_frames) else pd.DataFrame()
    if long_all.empty:
        raise SystemExit("No climate data parsed. Check data/raw/wikipedia/ and logs/pipeline.log")
    long_all = choose_primary_tables(long_all)
    notes_all = pd.concat(note_frames, ignore_index=True) if note_frames else pd.DataFrame()
    monthly, annual, duplicates = build_monthly_annual(long_all)
    rejected = rejected_cells(long_all, duplicates)

    long_all.to_csv(INTERIM_DIR / "wikipedia_climate_long.csv", index=False)
    notes_all.to_csv(INTERIM_DIR / "wikipedia_table_notes.csv", index=False)
    monthly.to_csv(OUT_DIR / "wikipedia_climate_monthly.csv", index=False)
    annual.to_csv(OUT_DIR / "wikipedia_climate_annual.csv", index=False)
    rejected.to_csv(REJECT_DIR / "wikipedia_rejected_cells.csv", index=False)
    if not args.offline or not MANIFEST.exists():     # offline runs must not re-hash raw evidence
        pd.DataFrame(manifest).to_csv(MANIFEST, index=False)
    logging.info("Saved %d long rows, %d monthly rows, %d rejected/flagged cells", len(long_all), len(monthly), len(rejected))
    print(pd.DataFrame(manifest)[["city", "climate_tables_found", "cells_parsed", "revision_id"]].to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
