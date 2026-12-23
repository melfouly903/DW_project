"""Rebuild the NOAA daily table from the raw GHCN-Daily .dly files (offline).

Parsing rules are the ones in NOAA_Station_Discovery_Corrected.ipynb:
values are stored in tenths (deg C / mm), -9999 is missing, and any non-blank quality
flag rejects the observation. Every value slot is counted so raw rows reconcile.
"""
import calendar
from collections import Counter
from pathlib import Path

import pandas as pd

ELEMENTS = ["TMAX", "TMIN", "PRCP"]
NAMES = {"TMAX": "tmax_c", "TMIN": "tmin_c", "PRCP": "prcp_mm"}
OBS_COLS = ["station_id", "city", "station_name", "date", "element", "raw_value", "value",
            "measurement_flag", "quality_flag", "source_flag", "source"]


def station_names(path):
    with open(path, encoding="ascii") as fh:
        return {line[0:11]: line[41:71].strip() for line in fh if line.startswith("EG")}


def parse_dly(path, station_id, city, name):
    """Return (observations, parse_issues, counts)."""
    obs, issues, counts = [], [], Counter()
    with open(path, encoding="ascii") as fh:
        for number, line in enumerate(fh, start=1):
            line = line.rstrip("\r\n")
            counts["raw_lines"] += 1

            def issue(reason, day=""):
                issues.append({"file": Path(path).name, "line_number": number, "day": day,
                               "reject_reason": reason, "raw_line": line})

            if len(line) < 269 or line[0:11] != station_id or not line[11:17].isdigit():
                issue("malformed_line_or_station_mismatch")
                counts["rejected_lines"] += 1
                continue
            element = line[17:21]
            if element not in ELEMENTS:
                counts["lines_other_elements"] += 1
                continue
            year, month = int(line[11:15]), int(line[15:17])
            for day in range(1, 32):
                slot = line[21 + (day - 1) * 8: 29 + (day - 1) * 8]
                counts["value_slots"] += 1
                try:
                    raw = int(slot[0:5])
                except ValueError:
                    issue("non_numeric_value", day)
                    counts["rejected_parse"] += 1
                    continue
                if raw == -9999:
                    counts["missing_sentinel"] += 1
                    continue
                try:
                    date = pd.Timestamp(year=year, month=month, day=day)
                except ValueError:
                    issue("invalid_date", day)
                    counts["rejected_parse"] += 1
                    continue
                obs.append({"station_id": station_id, "city": city, "station_name": name, "date": date,
                            "element": element, "raw_value": raw, "value": raw / 10.0,
                            "measurement_flag": slot[5].strip(), "quality_flag": slot[6].strip(),
                            "source_flag": slot[7].strip(), "source": "NOAA"})
    return obs, issues, counts


def missingness(daily, selection, warning_share):
    rows = []
    for _, st in selection.dropna(subset=["station_id"]).iterrows():
        data = daily[daily.station_id == st.station_id]
        for element in ELEMENTS:
            years = data.loc[data[NAMES[element]].notna(), "date"].dt.year.value_counts()
            for year in range(int(st[f"{element}_first_year"]), int(st[f"{element}_last_year"]) + 1):
                expected = 366 if calendar.isleap(year) else 365
                valid = int(years.get(year, 0))
                share = (expected - valid) / expected
                rows.append({"station_id": st.station_id, "city": st.city, "year": year, "element": element,
                             "expected_calendar_days": expected, "valid_days": valid,
                             "missing_days": expected - valid, "missing_percent": round(share * 100, 2),
                             "quality_status": "HIGH MISSINGNESS" if share > warning_share else "ACCEPTABLE"})
    return pd.DataFrame(rows)


def rebuild(root, cities_config, warning_share):
    """cities_config is config.yaml's `cities` mapping. Returns the reconciliation table."""
    root = Path(root)
    processed, rejected, reports = root / "data/interim", root / "data/rejected", root / "reports"
    for folder in (processed, rejected, reports):
        folder.mkdir(parents=True, exist_ok=True)
    names = station_names(root / "data/raw/noaa_reference/ghcnd-stations.txt")

    obs, issues, recon = [], [], []
    for city, cfg in cities_config.items():
        sid = cfg.get("noaa_station")
        if not sid:
            continue
        o, i, c = parse_dly(root / f"data/raw/noaa_daily/{sid}.dly", sid, city, names[sid])
        obs += o
        issues += i
        recon.append({"city": city, "station_id": sid, **{k: c[k] for k in (
            "raw_lines", "rejected_lines", "lines_other_elements", "value_slots",
            "missing_sentinel", "rejected_parse")}, "parsed_values": len(o)})

    long = pd.DataFrame(obs, columns=OBS_COLS)
    bad_quality = long[long.quality_flag != ""].assign(reject_reason="non_empty_NOAA_quality_flag")
    accepted = long[long.quality_flag == ""]
    dup = accepted.duplicated(["station_id", "date", "element"], keep=False)
    bad_dup = accepted[dup].assign(reject_reason="duplicate_station_date_element_key")
    accepted = accepted[~dup]

    daily = accepted.pivot(index=["station_id", "city", "station_name", "date"],
                           columns="element", values="value").reset_index()
    daily.columns.name = None
    daily = daily.reindex(columns=["station_id", "city", "station_name", "date", *ELEMENTS])
    daily = daily.rename(columns=NAMES)[["station_id", "city", "station_name", "date",
                                        "prcp_mm", "tmax_c", "tmin_c"]]
    daily["source"] = "NOAA"
    bad_temp = daily[daily.tmin_c > daily.tmax_c].assign(reject_reason="tmin_greater_than_tmax")
    daily = daily.drop(index=bad_temp.index).sort_values(["city", "date"]).reset_index(drop=True)

    daily.to_csv(processed / "noaa_daily_cleaned.csv", index=False)
    accepted.to_csv(processed / "noaa_observations_long_accepted.csv", index=False)
    bad_quality.to_csv(rejected / "noaa_rejected_quality_records.csv", index=False)
    bad_dup.to_csv(rejected / "noaa_rejected_duplicate_observations.csv", index=False)
    bad_temp.to_csv(rejected / "noaa_invalid_temperature_records.csv", index=False)
    pd.DataFrame(issues, columns=["file", "line_number", "day", "reject_reason", "raw_line"]).to_csv(
        rejected / "noaa_parse_issues.csv", index=False)

    selection = pd.read_csv(reports / "final_noaa_station_selection.csv")
    by_year = missingness(daily, selection, warning_share)
    by_year.to_csv(reports / "noaa_missing_by_element_year.csv", index=False)
    summary = by_year.groupby(["station_id", "city", "element"], as_index=False).agg(
        total_expected_days=("expected_calendar_days", "sum"), total_valid_days=("valid_days", "sum"),
        total_missing_days=("missing_days", "sum"))
    summary["missing_percent"] = (summary.total_missing_days / summary.total_expected_days * 100).round(2)
    summary.to_csv(reports / "noaa_missing_summary_by_station.csv", index=False)

    table = pd.DataFrame(recon)
    for col, frame in [("rejected_quality", bad_quality), ("rejected_duplicate", bad_dup),
                       ("accepted_values", accepted), ("rejected_tmin_gt_tmax_days", bad_temp),
                       ("final_daily_rows", daily)]:
        table[col] = table.station_id.map(frame.station_id.value_counts()).fillna(0).astype(int)
    table["slots_reconcile"] = table.value_slots == table[[
        "missing_sentinel", "rejected_parse", "rejected_quality", "rejected_duplicate",
        "accepted_values"]].sum(axis=1)
    table.to_csv(reports / "noaa_row_reconciliation.csv", index=False)
    return table
