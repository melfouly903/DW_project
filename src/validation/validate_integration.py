"""Validate the integrated NOAA / Open-Meteo dataset and export every large difference.

Reads : data/interim/matched_comparison.csv   (made by src/integration/merge_sources.py)
Writes: reports/large_differences.csv         every paired day whose |difference| exceeds a threshold
        reports/integration_report.md         checks and counts appended

Large differences are INVESTIGATION CASES. Nothing is removed or corrected: NOAA station
values and Open-Meteo grid/reanalysis values can legitimately differ a lot on single days.
"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
COMP = ROOT / "data/interim/matched_comparison.csv"
REPORTS = ROOT / "reports"

# Thresholds for "large difference" (absolute, NOAA minus Open-Meteo). Agree them as a team.
THRESH = {"tmax_c": 8.0, "tmin_c": 8.0, "prcp_mm": 20.0}
TOP_N = 10


def main():
    if not COMP.exists():
        raise FileNotFoundError(f"{COMP} not found. Run src/integration/merge_sources.py first.")
    df = pd.read_csv(COMP)

    status = df["match_status"].value_counts().to_dict()
    checks = {
        "total_rows": len(df),
        "duplicate_city_date_keys": int(df.duplicated(["city", "date"]).sum()),
        "noaa_tmin_greater_than_tmax": int((df["tmin_c_noaa"] > df["tmax_c_noaa"]).sum()),
        "open_meteo_tmin_greater_than_tmax": int((df["tmin_c_open_meteo"] > df["tmax_c_open_meteo"]).sum()),
        "negative_precip_noaa": int((df["prcp_mm_noaa"] < 0).sum()),
        "negative_precip_open_meteo": int((df["prcp_mm_open_meteo"] < 0).sum()),
        "match_status_counts_sum_equals_rows": sum(status.values()) == len(df),
    }

    frames = []
    for var, limit in THRESH.items():
        diff = df[f"{var}_noaa"] - df[f"{var}_open_meteo"]
        mask = diff.abs() > limit
        x = df.loc[mask, ["city", "date", f"{var}_noaa", f"{var}_open_meteo"]].copy()
        x.columns = ["city", "date", "noaa_value", "open_meteo_value"]
        x.insert(2, "variable", var)
        x["difference_noaa_minus_open_meteo"] = diff[mask]
        x["abs_difference"] = x["difference_noaa_minus_open_meteo"].abs()
        x["threshold"] = limit
        frames.append(x)
    out = pd.concat(frames, ignore_index=True).sort_values(
        ["variable", "abs_difference"], ascending=[True, False])
    out.to_csv(REPORTS / "large_differences.csv", index=False)

    lines = ["", "## Content checks on the merged table", "",
             "Source: `data/interim/matched_comparison.csv`.", ""]
    lines += [f"- {k}: {v}" for k, v in checks.items()]
    lines += ["", "### Large differences (kept, not removed)",
              "Thresholds (absolute NOAA minus Open-Meteo): "
              + ", ".join(f"{k} > {v}" for k, v in THRESH.items()) + ".",
              "Full list: `large_differences.csv`. These are cases to investigate, not confirmed errors.", ""]
    for var in THRESH:
        sub = out[out["variable"] == var]
        lines.append(f"#### {var}: {len(sub)} cases")
        if len(sub):
            by_city = sub.groupby("city").size().to_dict()
            lines.append("By city: " + ", ".join(f"{c} {n}" for c, n in by_city.items()))
            lines.append("")
            lines.append("| city | date | NOAA | Open-Meteo | NOAA - Open-Meteo |")
            lines.append("|---|---|---|---|---|")
            for _, r in sub.head(TOP_N).iterrows():
                lines.append(f"| {r.city} | {r.date} | {r.noaa_value} | {r.open_meteo_value} | {r.difference_noaa_minus_open_meteo:.1f} |")
        lines.append("")
    with open(REPORTS / "integration_report.md", "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

    print(checks)
    print(out.groupby("variable").size().to_dict())


if __name__ == "__main__":
    main()
