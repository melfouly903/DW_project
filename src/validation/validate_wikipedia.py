"""Validation checks for the Wikipedia part of the project (Person 3).

Reads what src/ingestion/wikipedia_scraper.py and src/features/text_features.py produced and writes
  reports/wikipedia_validation_report.md      every check: name, severity, passed, failing_rows
  reports/wikipedia_validation_failures.csv   the failing rows themselves (nothing is deleted)

severity "error"   = the data cannot be trusted until this is fixed (exit code 1)
severity "warning" = worth reading, but can be a real property of the source
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_CITIES = ["Cairo", "Alexandria", "Aswan", "Hurghada", "Luxor", "Mansoura"]
PLAUSIBLE = {"wiki_tmax_mean_c": (-5, 55), "wiki_tmin_mean_c": (-15, 40), "wiki_tmean_c": (-10, 50),
             "wiki_prcp_mm": (0, 300), "wiki_prcp_days": (0, 31), "wiki_rel_humidity_pct": (0, 100)}


def run_checks(root: Path):
    raw = root / "data/raw/wikipedia"
    proc, interim, rej = root / "data/interim", root / "data/interim", root / "data/rejected"
    man = pd.read_csv(raw / "MANIFEST_wikipedia.csv")
    long = pd.read_csv(interim / "wikipedia_climate_long.csv")
    monthly = pd.read_csv(proc / "wikipedia_climate_monthly.csv")
    notes_path = proc / "wikipedia_footnotes.csv"
    checks, failures = [], []

    def add(name, severity, bad: pd.DataFrame, detail=""):
        checks.append({"check": name, "severity": severity, "passed": bad.empty, "failing_rows": len(bad), "detail": detail})
        if not bad.empty:
            f = bad.copy()
            f.insert(0, "check", name)
            failures.append(f)

    # 1. all six cities present in the manifest
    missing = [c for c in EXPECTED_CITIES if c not in set(man["city"])]
    add("all_six_cities_in_manifest", "error", pd.DataFrame({"missing_city": missing}))

    # 2. raw file hashes (raw is sacred)
    bad = []
    for _, r in man.iterrows():
        f = root / r["file"]
        if not f.exists():
            bad.append({"file": r["file"], "problem": "file missing"})
        elif hashlib.sha256(f.read_bytes()).hexdigest() != r["sha256"]:
            bad.append({"file": r["file"], "problem": "sha256 differs from manifest"})
    add("raw_html_matches_manifest_sha256", "error", pd.DataFrame(bad))

    # 3. every page has at least one climate table
    add("every_page_has_a_climate_table", "error", man[man["climate_tables_found"] < 1][["city", "file"]])

    # 4. revision id and retrieval time recorded (reproducibility)
    incomplete = man[man["revision_id"].isna() | man["retrieved_at_utc"].isna()][["city", "revision_id", "retrieved_at_utc"]]
    add("revision_id_and_retrieval_time_recorded", "warning", incomplete,
        "needed to say exactly which version of the page was scraped")

    # 5. manifest cell counts reconcile with the long table
    counts = long.groupby("city").size().rename("rows_in_long").reset_index().merge(
        man[["city", "cells_parsed"]], on="city", how="outer")
    add("manifest_cells_equal_long_rows", "error", counts[counts["rows_in_long"] != counts["cells_parsed"]])

    # 6. exactly one primary table per city
    prim = monthly[monthly["is_primary_table"].astype(str) == "True"].groupby("city")["table_index"].nunique().reset_index()
    prim = prim.merge(pd.DataFrame({"city": EXPECTED_CITIES}), on="city", how="right").fillna(0)
    add("exactly_one_primary_table_per_city", "error", prim[prim["table_index"] != 1])

    # 7. 12 months per table
    per = monthly.groupby(["city", "table_index"]).size().reset_index(name="months")
    add("twelve_months_per_table", "error", per[per["months"] != 12])

    # 8. primary tables have tmax and tmin for all 12 months
    p = monthly[monthly["is_primary_table"].astype(str) == "True"]
    miss = p[p["wiki_tmax_mean_c"].isna() | p["wiki_tmin_mean_c"].isna()][["city", "table_index", "month"]]
    add("primary_tables_have_tmax_and_tmin_every_month", "error", miss)

    # 9. tmax >= tmin
    inv = monthly[monthly["wiki_tmax_mean_c"] < monthly["wiki_tmin_mean_c"]][["city", "table_index", "month", "wiki_tmax_mean_c", "wiki_tmin_mean_c"]]
    add("tmax_not_below_tmin", "error", inv)

    # 10. plausible ranges
    out = []
    for col, (lo, hi) in PLAUSIBLE.items():
        if col in monthly.columns:
            b = monthly[(monthly[col] < lo) | (monthly[col] > hi)][["city", "table_index", "month", col]].copy()
            b["column"], b["value"] = col, b[col]
            out.append(b.drop(columns=[col]))
    add("values_inside_plausible_range_for_egypt", "error", pd.concat(out, ignore_index=True) if out else pd.DataFrame())

    # 11. daily mean close to the mid-range of max and min
    if "wiki_tmean_c" in monthly.columns:
        mid = (monthly["wiki_tmax_mean_c"] + monthly["wiki_tmin_mean_c"]) / 2
        far = monthly[(monthly["wiki_tmean_c"] - mid).abs() > 1.5][["city", "table_index", "month", "wiki_tmean_c"]]
        add("daily_mean_within_1.5C_of_midrange", "warning", far, "Climate-Data.org tables may define the mean differently")

    # 12. metric and imperial values agree
    add("metric_and_imperial_values_agree", "error", long[long["cell_flags"].fillna("").str.contains("metric_imperial_mismatch")][
        ["city", "table_index", "row_label", "month", "raw_text"]])

    # 13. no cell left as unparsed text
    add("no_unparsed_cells", "error", long[long["cell_flags"].fillna("").str.contains("unparsed")][
        ["city", "table_index", "row_label", "month", "raw_text"]])

    # 14. precipitation 'trace' converted to 0.0 mm and still flagged
    tr = long[long["cell_flags"].fillna("").str.contains("trace") & (long["value_metric"] != 0)]
    add("trace_precipitation_counted_as_zero", "error", tr[["city", "row_label", "month", "raw_text", "value_metric"]])

    # 15. every table has a reference period in its title (else it is only a flagged assumption)
    nop = monthly[monthly["period_start"].isna()].groupby(["city", "table_index", "table_title"]).size().reset_index(name="months")
    add("every_table_has_a_reference_period", "warning", nop, "tables without a period are compared with an ASSUMED period")

    # 16. footnotes resolved to their reference text
    if notes_path.exists():
        notes = pd.read_csv(notes_path)
        un = notes[notes["footnote_id"].notna() & notes["reference_text"].isna()][["city", "table_index", "kind", "marker", "footnote_id"]]
        add("every_footnote_resolved_to_reference_text", "warning", un)

    # 17. rejected / flagged cells are saved, never deleted
    rej_path = rej / "wikipedia_rejected_cells.csv"
    expected_rej = int(long["cell_flags"].fillna("").str.contains("unparsed|metric_imperial_mismatch|missing").sum())
    got = pd.read_csv(rej_path) if rej_path.exists() else pd.DataFrame()
    n_dup = int((got.get("reject_reason", pd.Series(dtype=str)) == "duplicate_element_in_table").sum()) if len(got) else 0
    add("flagged_cells_are_saved_in_rejected_file", "error",
        pd.DataFrame([{"expected_at_least": expected_rej, "found": len(got) - n_dup}]) if len(got) - n_dup < expected_rej else pd.DataFrame())
    return pd.DataFrame(checks), (pd.concat(failures, ignore_index=True) if failures else pd.DataFrame())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    checks, failures = run_checks(root)
    rep = root / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    failures.to_csv(rep / "wikipedia_validation_failures.csv", index=False)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["# Wikipedia validation report", "",
             f"_Auto-generated by `src/validation/validate_wikipedia.py` on {now}._", "",
             "| check | severity | passed | failing_rows | detail |", "|---|---|---|---|---|"]
    for r in checks.itertuples(index=False):
        lines.append(f"| {r.check} | {r.severity} | {'PASS' if r.passed else 'FAIL'} | {r.failing_rows} | {r.detail} |")
    n_err = int(((~checks["passed"]) & (checks["severity"] == "error")).sum())
    n_warn = int(((~checks["passed"]) & (checks["severity"] == "warning")).sum())
    lines += ["", f"**{int(checks['passed'].sum())} of {len(checks)} checks passed; {n_err} error(s), {n_warn} warning(s).**",
              "", "Failing rows are listed in `reports/wikipedia_validation_failures.csv` (kept, not deleted)."]
    (rep / "wikipedia_validation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(checks[["check", "severity", "passed", "failing_rows"]].to_string(index=False))
    print(f"\n{n_err} error(s), {n_warn} warning(s)")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
