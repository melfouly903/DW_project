"""Text features from the cached Wikipedia pages (Person 3).

Reads the HTML saved by src/ingestion/wikipedia_scraper.py (no network) and extracts what the
numeric tables cannot tell us:
  * the prose of the "Climate" section and simple features computed from it
    (Köppen code, climate descriptors, rainfall wording, temperatures quoted in the text);
  * for every climate table: reference period, who the data source is (NOAA, Climate-Data.org ...),
    how many footnotes / special symbols / flagged cells it has;
  * a resolved footnote table (marker -> text of the reference it points to).

Outputs
  data/interim/wikipedia_text_features.csv     one row per city
  data/interim/wikipedia_table_sources.csv     one row per climate table (period, source, reliability note)
  data/interim/wikipedia_footnotes.csv         footnotes / source lines with the reference text resolved
"""
from __future__ import annotations

import json
import logging
import time
import re
import sys
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/ingestion"))
import wikipedia_scraper as ws  # noqa: E402  (shares the parsing code, so both always agree)

RAW_DIR, OUT_DIR, INTERIM = ws.RAW_DIR, ws.OUT_DIR, ws.INTERIM_DIR

# Koeppen codes of the B, C, D, E groups only. The A group (Af, Am, As, Aw) is left out on purpose:
# "As" is also an ordinary English word at the start of a sentence, and no Egyptian city is tropical.
KOPPEN_RE = re.compile(r"\b(B[WS][hk]|C[sfw][abc]|D[sfw][abcd]|ET|EF)\b")
KOPPEN_WORD_RE = re.compile(r"k[öo]ppen", re.I)
DESCRIPTORS = [("hot desert", r"hot desert"), ("hot semi-arid", r"hot semi-arid"), ("cold desert", r"cold desert"),
               ("mediterranean", r"mediterranean"), ("subtropical", r"subtropical"),
               ("semi-arid", r"semi-arid"), ("arid", r"(?<!semi-)\barid\b")]
TEMP_RE = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*(?:°|º|˚)\s*C\b")
SOURCE_LABELS = [  # (regex on the source line / footnote, label)
    (r"noaa|world meteorological|wmo", "NOAA/WMO normals"),
    (r"climate-data\.org", "Climate-Data.org"),
    (r"voodoo skies", "Voodoo Skies (record temperatures)"),
    (r"danish meteorological|dmi", "Danish Meteorological Institute"),
    (r"deutscher wetterdienst|dwd", "Deutscher Wetterdienst"),
    (r"meteo climat|meteo-climat", "Meteo Climat"),
]


def _heading_level(node):
    """Return 1..6 if `node` is a heading (old markup <h2>, new markup <div class=mw-heading><h2>), else None."""
    if node.name and re.fullmatch(r"h[1-6]", node.name):
        return int(node.name[1])
    if node.name == "div" and any("mw-heading" in c for c in node.get("class", [])):
        h = node.find(re.compile(r"^h[1-6]$"))
        return int(h.name[1]) if h else None
    return None


def tidy_text(text: str) -> str:
    """Remove the spaces that get_text(" ") leaves around punctuation: '( BWh )' -> '(BWh)', 'Egypt .' -> 'Egypt.'."""
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def climate_section_text(soup: BeautifulSoup) -> str:
    """Paragraphs of the 'Climate' section: from its heading up to the next heading of the same or a
    higher level (so sub-sections of Climate are included, and so is a Climate h3 inside Geography).
    If the page has no 'Climate' heading, fall back to the paragraphs that mention the Koeppen system."""
    anchor = soup.find(id=re.compile(r"^Climate$", re.I))
    paragraphs = []
    if anchor is not None:
        heading = anchor if re.fullmatch(r"h[1-6]", anchor.name or "") else anchor.find_parent(re.compile(r"^h[1-6]$"))
        if heading is not None:
            level = int(heading.name[1])
            start = heading.parent if heading.parent is not None and _heading_level(heading.parent) else heading
            for sib in start.find_next_siblings():
                lvl = _heading_level(sib)
                if lvl is not None and lvl <= level:
                    break
                if sib.name == "p":
                    ws.strip_refs(sib)
                    paragraphs.append(ws.normalise_text(sib.get_text(" ", strip=True)))
    # Some pages place the Köppen sentence outside the formal Climate section.
    # Preserve the section prose, but append a distinct paragraph that names Köppen
    # when the section itself contains no extractable code (e.g. Cairo).
    section_text = " ".join(p for p in paragraphs if p)
    if not koppen_code(section_text):
        for sib in soup.find_all("p"):
            txt = sib.get_text(" ", strip=True)
            if KOPPEN_WORD_RE.search(txt) and KOPPEN_RE.search(txt):
                ws.strip_refs(sib)
                extra = ws.normalise_text(sib.get_text(" ", strip=True))
                if extra and extra not in section_text:
                    section_text = (section_text + " " + extra).strip()
    if not section_text:
        for sib in soup.find_all("p"):
            txt = sib.get_text(" ", strip=True)
            if KOPPEN_WORD_RE.search(txt):
                ws.strip_refs(sib)
                paragraphs.append(ws.normalise_text(sib.get_text(" ", strip=True)))
        section_text = " ".join(p for p in paragraphs if p)
    return tidy_text(section_text)


def koppen_code(text: str) -> str:
    """Return a climate-group code from prose that explicitly mentions the Köppen system.

    The code may occur immediately before the phrase "Köppen climate classification"
    (as in Cairo's cached article), so search the whole sentence rather than only text
    following the word Köppen.
    """
    if not KOPPEN_WORD_RE.search(text):
        return ""
    hit = KOPPEN_RE.search(text)
    return hit.group(1) if hit else ""


def text_features(text: str) -> dict:
    low = text.lower()
    temps = [float(t) for t in TEMP_RE.findall(ws.normalise_text(text))]
    return {
        "climate_text_chars": len(text),
        "climate_text_words": len(text.split()),
        "koppen_code": koppen_code(text),
        "climate_descriptors": ";".join(name for name, pattern in DESCRIPTORS if re.search(pattern, low)),
        "n_temperatures_in_text": len(temps),
        "max_temperature_in_text_c": max(temps) if temps else None,
        "min_temperature_in_text_c": min(temps) if temps else None,
        "rain_word_count": len(re.findall(r"\b(rain|rainfall|precipitation|showers?)\b", low)),
        "says_rain_rare": bool(re.search(r"\b(rare|rarely|scarce|little rain|seldom)\b", low)),
        "mentions_wind_or_dust": bool(re.search(r"khamsin|sandstorm|dust storm|haboob", low)),
    }


def table_records(long_df: pd.DataFrame, city: str) -> dict:
    """Record high / low of the primary table, to compare with the extremes quoted in the prose.
    Informational only: the prose may quote another station or period than the table."""
    if long_df.empty:
        return {}
    g = long_df[(long_df["city"] == city) & (long_df["is_primary_table"].astype(str) == "True")]
    hi = g.loc[g["element"] == "record_high", "value_metric"].max()
    lo = g.loc[g["element"] == "record_low", "value_metric"].min()
    return {"table_record_high_c": None if pd.isna(hi) else float(hi),
            "table_record_low_c": None if pd.isna(lo) else float(lo)}


def label_source(text: str) -> list:
    return [label for pattern, label in SOURCE_LABELS if re.search(pattern, text, re.I)]


def table_source_rows(city: str, tables: list, refs: dict, long_df: pd.DataFrame) -> list:
    out = []
    for t in tables:
        sub = long_df[(long_df["city"] == city) & (long_df["table_index"] == t["table_index"])] if not long_df.empty else long_df
        source_text = " | ".join(n["text"] for n in t["notes"] if n["kind"] == "source_line")
        resolved = " | ".join(refs.get(tg, "") for n in t["notes"] for tg, _ in n["targets"])
        labels = sorted(set(label_source(source_text + " " + resolved)))
        flags = sub["cell_flags"].fillna("") if not sub.empty else pd.Series(dtype=str)
        has_period = t["period_start"] is not None
        if not has_period:
            note = "no reference period in the table title: do NOT assume 1991-2020"
        elif labels == ["Climate-Data.org"]:
            note = "Climate-Data.org only: methodology differs from station normals, treat with caution"
        else:
            note = ""
        out.append({"city": city, "table_index": t["table_index"], "table_title": t["title"],
                    "period_start": t["period_start"], "period_end": t["period_end"],
                    "extremes_start": t["extremes_start"], "has_reference_period": has_period,
                    "source_labels": ";".join(labels), "source_lines": source_text,
                    "n_footnotes": sum(len(n["targets"]) for n in t["notes"]) +
                                   sum(len(r["label_targets"]) + sum(len(c["targets"]) for c in r["cells"]) for r in t["rows"]),
                    "n_cells": len(sub), "n_trace_cells": int(flags.str.contains("trace").sum()),
                    "n_missing_cells": int(flags.str.contains("missing").sum()),
                    "n_unparsed_cells": int(flags.str.contains("unparsed").sum()),
                    "n_symbol_cells": int(flags.str.contains("has_symbol").sum()),
                    "n_conversion_mismatch": int(flags.str.contains("metric_imperial_mismatch").sum()),
                    "caution": note})
    return out


def main():
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s")
    long_path = INTERIM / "wikipedia_climate_long.csv"
    if not long_path.exists():
        raise FileNotFoundError(f"{long_path} not found: run src/ingestion/wikipedia_scraper.py first")
    long_df = pd.read_csv(long_path)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    feats, sources, foots = [], [], []
    for city, title in ws.PAGES.items():
        stem = ws.page_stem(city, title)
        html_path, meta_path = RAW_DIR / f"{stem}.html", RAW_DIR / f"{stem}.meta.json"
        if not html_path.exists():
            logging.warning("%s: cached HTML missing, skipped", city)
            continue
        soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "lxml")
        refs = ws.reference_texts(soup)
        tables = ws.parse_climate_tables(soup)
        text = climate_section_text(soup)
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        row = {"city": city, "page_title": title, "revision_id": meta.get("revision_id"),
               "climate_section_found": bool(text), "n_climate_tables": len(tables), **text_features(text),
               **table_records(long_df, city), "climate_text": text}
        if row.get("table_record_high_c") is not None and row["max_temperature_in_text_c"] is not None:
            row["text_max_minus_table_record_high_c"] = round(row["max_temperature_in_text_c"] - row["table_record_high_c"], 2)
        srows = table_source_rows(city, tables, refs, long_df)
        sources += srows
        row["table_sources"] = ";".join(sorted({s for r in srows for s in r["source_labels"].split(";") if s}))
        feats.append(row)
    pd.DataFrame(feats).to_csv(OUT_DIR / "wikipedia_text_features.csv", index=False)
    pd.DataFrame(sources).to_csv(OUT_DIR / "wikipedia_table_sources.csv", index=False)
    notes_path = INTERIM / "wikipedia_table_notes.csv"
    if notes_path.exists():
        notes = pd.read_csv(notes_path)
        notes["source_labels"] = (notes["text"].fillna("") + " " + notes["reference_text"].fillna("")).map(
            lambda s: ";".join(label_source(s)))
        notes.to_csv(OUT_DIR / "wikipedia_footnotes.csv", index=False)
    logging.info("Saved text features for %d cities", len(feats))
    print(pd.DataFrame(feats)[["city", "koppen_code", "climate_descriptors", "n_temperatures_in_text", "table_sources"]].to_string(index=False))


if __name__ == "__main__":
    main()
