"""Create a source-stacked daily dataset and an outer-joined NOAA / Open-Meteo comparison (v2).

Outputs
  data/interim/matched_comparison.csv              outer join on city+date, one row per key
  reports/source_comparison_metrics.csv            pooled metrics (all cities together)
  reports/source_comparison_by_city.csv            metrics per city and variable
  reports/source_comparison_by_city_decade.csv     metrics per city, decade and variable
  reports/precip_event_agreement_by_city.csv       wet-day agreement (precipitation is zero-inflated)
  reports/integration_report.md                    AUTO-GENERATED. Do not edit by hand:
                                                   write manual analysis in reports/integration_findings.md
"""
from pathlib import Path
import logging
import time
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
NOAA_PATH = ROOT / "data/interim/noaa_daily_cleaned.csv"
OPEN_METEO_PATH = ROOT / "data/interim/open_meteo_daily.csv"
OM_MANIFEST = ROOT / "data/raw/open_meteo/MANIFEST_open_meteo.csv"
INTERIM = ROOT / "data/interim"
REPORTS = ROOT / "reports"
LOG = ROOT / "logs/pipeline.log"
KEYS = ["city", "date"]
VALUE_COLS = ["tmax_c", "tmin_c", "prcp_mm"]
WET_MM = 1.0   # threshold for a "wet day" in the event-agreement table


def log_setup():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(filename=LOG, level=logging.INFO,
                        format="%(asctime)sZ %(levelname)s %(message)s", encoding="utf-8")


def load_source(path: Path, source_name: str) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}. Run the ingestion stage first.")
    df = pd.read_csv(path)
    required = set(KEYS + VALUE_COLS)
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{source_name} is missing required columns: {sorted(missing)}")
    df["city"] = df["city"].astype(str).str.strip()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    if df["date"].isna().any():
        raise ValueError(f"{source_name} contains invalid dates")
    for col in VALUE_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if df.duplicated(KEYS).any():
        examples = df.loc[df.duplicated(KEYS, keep=False), KEYS].head(10).to_dict("records")
        raise ValueError(f"{source_name} has duplicate city/date keys; resolve before merging. Examples: {examples}")
    df["source"] = source_name
    return df


def md_table(df: pd.DataFrame, floatfmt: str = "{:.3f}") -> list:
    """Small markdown table writer (avoids needing the optional `tabulate` package)."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in df.iterrows():
        cells = []
        for c in cols:
            v = row[c]
            if isinstance(v, (float, np.floating)):
                cells.append("" if pd.isna(v) else floatfmt.format(v))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def diff_stats(d: pd.Series) -> dict:
    return {"paired_values": int(d.count()),
            "mean_difference_noaa_minus_open_meteo": d.mean() if len(d) else np.nan,
            "median_difference": d.median() if len(d) else np.nan,
            "mean_absolute_difference": d.abs().mean() if len(d) else np.nan,
            "rmse": float(np.sqrt((d ** 2).mean())) if len(d) else np.nan,
            "max_absolute_difference": d.abs().max() if len(d) else np.nan}


def main():
    log_setup(); INTERIM.mkdir(parents=True, exist_ok=True); REPORTS.mkdir(parents=True, exist_ok=True)
    noaa = load_source(NOAA_PATH, "NOAA")
    om = load_source(OPEN_METEO_PATH, "Open-Meteo")

    # 1) Source-stacked dataset (one row per source per city/date).
    combined = pd.concat([noaa, om], ignore_index=True, sort=False)
    combined = combined.sort_values(["city", "date", "source"]).reset_index(drop=True)

    # 2) Side-by-side outer join: one row per city/date key, source values kept separate.
    left = noaa[KEYS + VALUE_COLS].rename(columns={c: f"{c}_noaa" for c in VALUE_COLS})
    right = om[KEYS + VALUE_COLS].rename(columns={c: f"{c}_open_meteo" for c in VALUE_COLS})
    comparison = left.merge(right, on=KEYS, how="outer", indicator=True, validate="one_to_one")
    comparison["match_status"] = comparison["_merge"].map(
        {"both": "matched", "left_only": "NOAA_only", "right_only": "Open-Meteo_only"})
    comparison.drop(columns="_merge", inplace=True)

    # Context flags: is a one-sided key outside the *other* source's date span?
    # (explains why a key is one-sided: different windows vs. a missing day inside the window)
    spans = {}
    for name, df in (("noaa", noaa), ("open_meteo", om)):
        spans[name] = df.groupby("city")["date"].agg(**{f"{name}_first": "min", f"{name}_last": "max"})
        comparison = comparison.merge(spans[name], left_on="city", right_index=True, how="left")
        first, last = comparison[f"{name}_first"], comparison[f"{name}_last"]
        comparison[f"in_{name}_span"] = first.notna() & (comparison["date"] >= first) & (comparison["date"] <= last)
        comparison.drop(columns=[f"{name}_first", f"{name}_last"], inplace=True)

    for col in VALUE_COLS:
        comparison[f"{col}_difference_noaa_minus_open_meteo"] = comparison[f"{col}_noaa"] - comparison[f"{col}_open_meteo"]
        comparison[f"paired_{col}"] = comparison[f"{col}_noaa"].notna() & comparison[f"{col}_open_meteo"].notna()
    comparison = comparison.sort_values(KEYS).reset_index(drop=True)
    comparison.to_csv(INTERIM / "matched_comparison.csv", index=False)

    counts = comparison["match_status"].value_counts().to_dict()
    matched = comparison[comparison.match_status.eq("matched")].copy()
    matched["year"] = matched["date"].str[:4].astype(int)
    matched["decade"] = (matched["year"] // 10) * 10

    # 3) Pooled metrics (all cities together) -- keep for continuity, but read the per-city file too.
    pooled = []
    for col in VALUE_COLS:
        d = matched[f"{col}_difference_noaa_minus_open_meteo"].dropna()
        pooled.append({"variable": col, **diff_stats(d)})
    pooled_df = pd.DataFrame(pooled)
    pooled_df.to_csv(REPORTS / "source_comparison_metrics.csv", index=False)

    # 4) Per-city and per-city-per-decade metrics (pooled numbers hide opposite-signed city biases).
    by_city, by_decade = [], []
    for city, g in matched.groupby("city"):
        for col in VALUE_COLS:
            pair = g[[f"{col}_noaa", f"{col}_open_meteo", "date", "decade"]].dropna(subset=[f"{col}_noaa", f"{col}_open_meteo"])
            if pair.empty:
                continue
            d = pair[f"{col}_noaa"] - pair[f"{col}_open_meteo"]
            corr = pair[f"{col}_noaa"].corr(pair[f"{col}_open_meteo"]) if len(pair) > 2 else np.nan
            by_city.append({"city": city, "variable": col, **diff_stats(d), "correlation": corr,
                            "first_pair_date": pair["date"].min(), "last_pair_date": pair["date"].max()})
            for dec, pg in pair.groupby("decade"):
                dd = pg[f"{col}_noaa"] - pg[f"{col}_open_meteo"]
                by_decade.append({"city": city, "decade": int(dec), "variable": col, **diff_stats(dd)})
    by_city_df = pd.DataFrame(by_city)
    by_city_df.to_csv(REPORTS / "source_comparison_by_city.csv", index=False)
    pd.DataFrame(by_decade).to_csv(REPORTS / "source_comparison_by_city_decade.csv", index=False)

    # 5) Precipitation is zero-inflated: mean absolute difference alone is misleading, so add wet-day agreement.
    events = []
    for city, g in matched.groupby("city"):
        p = g[["prcp_mm_noaa", "prcp_mm_open_meteo"]].dropna()
        if p.empty:
            continue
        n_wet, o_wet = p["prcp_mm_noaa"] >= WET_MM, p["prcp_mm_open_meteo"] >= WET_MM
        events.append({"city": city, "paired_days": len(p), f"noaa_wet_days_ge_{WET_MM}mm": int(n_wet.sum()),
                       f"open_meteo_wet_days_ge_{WET_MM}mm": int(o_wet.sum()),
                       "share_of_noaa_wet_days_also_wet_in_open_meteo": (n_wet & o_wet).sum() / n_wet.sum() if n_wet.sum() else np.nan,
                       "share_of_open_meteo_wet_days_also_wet_in_noaa": (n_wet & o_wet).sum() / o_wet.sum() if o_wet.sum() else np.nan,
                       "mean_prcp_noaa_mm": p["prcp_mm_noaa"].mean(), "mean_prcp_open_meteo_mm": p["prcp_mm_open_meteo"].mean()})
    events_df = pd.DataFrame(events)
    events_df.to_csv(REPORTS / "precip_event_agreement_by_city.csv", index=False)

    # 6) Auto-generated report.
    by_status_city = pd.crosstab(comparison["city"], comparison["match_status"]).reindex(
        columns=["NOAA_only", "Open-Meteo_only", "matched"], fill_value=0).reset_index()
    noaa_only = comparison[comparison.match_status.eq("NOAA_only")]
    om_only = comparison[comparison.match_status.eq("Open-Meteo_only")]
    n_in, n_out = int(noaa_only["in_open_meteo_span"].sum()), int((~noaa_only["in_open_meteo_span"]).sum())
    o_in, o_out = int(om_only["in_noaa_span"].sum()), int((~om_only["in_noaa_span"]).sum())
    pair_counts = {c: int(comparison[f"paired_{c}"].sum()) for c in VALUE_COLS}
    matched_without_tmax = int((matched["paired_tmax_c"] == False).sum())

    prov = ["- Manifest not found (`data/raw/open_meteo/MANIFEST_open_meteo.csv`): provenance not available."]
    if OM_MANIFEST.exists():
        man = pd.read_csv(OM_MANIFEST)
        if "model" in man.columns:
            cols = ["file", "model", "point_type", "requested_latitude", "requested_longitude",
                    "grid_latitude", "grid_longitude", "grid_elevation_m", "rows"]
            prov = md_table(man[[c for c in cols if c in man.columns]].assign(
                file=lambda x: x["file"].str.split("/").str[-1]), floatfmt="{:.4f}")
        else:
            prov = ["- Manifest is from the v1 format (no `model` column): model not recorded."]

    report = ["# Integration Report (auto-generated)", "",
              "> Generated by `src/integration/merge_sources.py`. Manual interpretation lives in `integration_findings.md`.", "",
              "## Inputs",
              f"- NOAA input: `{NOAA_PATH.relative_to(ROOT).as_posix()}` ({len(noaa):,} rows)",
              f"- Open-Meteo input: `{OPEN_METEO_PATH.relative_to(ROOT).as_posix()}` ({len(om):,} rows)",
              "- Matching key: `city + date`", "- Join: one-to-one outer merge after duplicate-key checks", "",
              "## Open-Meteo provenance (from the manifest)", *prov, "",
              "## Row counts",
              f"- NOAA rows: {len(noaa):,}", f"- Open-Meteo rows: {len(om):,}",
              f"- Source-stacked rows: {len(combined):,}", f"- Outer-joined comparison rows: {len(comparison):,}",
              f"- Matched city/date keys: {counts.get('matched', 0):,}",
              f"- NOAA-only keys: {counts.get('NOAA_only', 0):,}",
              f"- Open-Meteo-only keys: {counts.get('Open-Meteo_only', 0):,}", "",
              "## Match status by city", *md_table(by_status_city), "",
              "## Why keys are one-sided",
              f"- NOAA-only keys outside the Open-Meteo date span of that city (window difference): {n_out:,}",
              f"- NOAA-only keys inside the Open-Meteo span (Open-Meteo has no row that day): {n_in:,}",
              f"- Open-Meteo-only keys outside the NOAA first-last span (window difference, incl. Mansoura): {o_out:,}",
              f"- Open-Meteo-only keys inside the NOAA span (a day the NOAA table has no row for): {o_in:,}", "",
              "## Integration checks",
              "- Both sources have unique `city + date` keys: PASS (otherwise the script stops).",
              "- Dates parsed successfully: PASS (otherwise the script stops).",
              "- Source labels assigned before concatenation: PASS.",
              "- Outer-merge cardinality validated as one-to-one: PASS.",
              f"- Matched keys without a paired TMAX value: {matched_without_tmax:,} (`matched` means the key exists in both sources, not that every variable is present).",
              "- Content checks and large differences are appended below by `src/validation/validate_integration.py`.", "",
              "## Numeric comparison (pooled, all cities)",
              "Mean difference is NOAA minus Open-Meteo. Pairs are counted per variable (both values non-missing).",
              *md_table(pooled_df), "",
              "The pooled mean can hide opposite-signed city biases: see `source_comparison_by_city.csv`.", "",
              "## Per-city comparison", *md_table(by_city_df[["city", "variable", "paired_values",
                  "mean_difference_noaa_minus_open_meteo", "mean_absolute_difference", "rmse", "correlation",
                  "first_pair_date", "last_pair_date"]]), "",
              "## Precipitation wet-day agreement (>= 1 mm)", *md_table(events_df), "",
              "## Coverage and limitations",
              "- Differences are descriptive, not proof that either source is wrong: NOAA is a point station observation, Open-Meteo is a gridded reanalysis value.",
              "- Open-Meteo is requested at the NOAA station coordinates for NOAA cities, but the returned grid cell is coarser than a station (see grid coordinates above).",
              "- Mansoura is Open-Meteo-only (no NOAA station was selected), so it has no matched rows.",
              "- NOAA's daily table only contains dates with at least one accepted observation; days without a NOAA row are not explicit NaN rows.",
              "- Missing values inside matched rows are retained; metric counts are variable-specific.",
              "- Open-Meteo raw JSON is cached together with request metadata; offline reruns need those cached files.", ""]
    (REPORTS / "integration_report.md").write_text("\n".join(report), encoding="utf-8")
    logging.info("Integration complete: NOAA=%d Open-Meteo=%d combined=%d matched=%d",
                 len(noaa), len(om), len(combined), counts.get("matched", 0))
    print("Integration complete")
    print(f"NOAA={len(noaa):,}; Open-Meteo={len(om):,}; combined={len(combined):,}")
    print(f"Matched={counts.get('matched',0):,}; NOAA-only={counts.get('NOAA_only',0):,}; Open-Meteo-only={counts.get('Open-Meteo_only',0):,}")


if __name__ == "__main__":
    main()
