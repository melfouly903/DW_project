"""Compare the Wikipedia monthly climate normals with NOAA and Open-Meteo (Person 3).

Why this script exists
  Wikipedia publishes MONTHLY AVERAGES for a reference period (for example 1991-2020); NOAA and
  Open-Meteo give DAILY values. Comparing day by day makes no sense, so for every Wikipedia table
  this script rebuilds the same kind of monthly average from the daily data, for the SAME years:

    1. daily -> one value per city / year / month
         tmax, tmin   mean of the daily values
         tmean        mean of (tmax + tmin) / 2 on days where both exist (a mid-range estimate,
                      Wikipedia's "Daily mean" can be defined differently by its source)
         prcp         monthly total = mean daily rainfall of the valid days x days in the month
    2. a month is VALID only if at least MIN_VALID_DAY_FRACTION of its days have a value
       (NOAA has thousands of missing days, so this rule really changes the numbers)
    3. normal = mean of the valid months over the table's years; it is kept only if at least
       MIN_YEARS valid years exist, otherwise it stays empty and is flagged (never filled in)

Inputs   data/interim/wikipedia_climate_monthly.csv   (src/ingestion/wikipedia_scraper.py)
         data/interim/noaa_daily_cleaned.csv           (Person 1)
         data/interim/open_meteo_daily.csv             (Person 2)
Outputs  data/interim/monthly_climatology_noaa_open_meteo.csv   normals from the daily data
         data/interim/wikipedia_vs_sources_monthly.csv          one row per city/table/month/variable
         reports/wikipedia_comparison_by_city.csv                 bias, MAE, RMSE, correlation
         reports/wikipedia_comparison_report.md                   AUTO-GENERATED, do not edit by hand
         reports/figures/wikipedia_vs_sources_*.png               pandas figures (skip with --no-figures)
"""
from __future__ import annotations

import argparse
import logging
import time
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data/interim"
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"
LOG = ROOT / "logs/pipeline.log"

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MIN_VALID_DAY_FRACTION = 0.80      # a month needs >= 80 % of its days with a value
MIN_YEARS = 10                     # a normal needs >= 10 valid years (WMO asks for 80 % of 30)
STANDARD_PERIODS = [(1991, 2020), (1961, 1990)]
ASSUMED_PERIOD = (1991, 2020)      # ONLY for tables whose title gives no period (flagged period_assumed)

# comparison variable -> (column in the Wikipedia monthly file, column in the monthly stats, unit)
VARIABLES = {
    "tmax": ("wiki_tmax_mean_c", "tmax_mean", "degC"),
    "tmin": ("wiki_tmin_mean_c", "tmin_mean", "degC"),
    "tmean": ("wiki_tmean_c", "tmean_mid", "degC"),
    "prcp": ("wiki_prcp_mm", "prcp_month_mm", "mm"),
}
SOURCES = {"NOAA": PROC / "noaa_daily_cleaned.csv", "Open-Meteo": PROC / "open_meteo_daily.csv"}


def setup_logging():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.Formatter.converter = time.gmtime     # the "Z" suffix means UTC
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler()])


# ----------------------------------------------------------------------------- daily -> monthly
def monthly_stats(daily: pd.DataFrame, min_fraction: float = MIN_VALID_DAY_FRACTION) -> pd.DataFrame:
    """One row per city/year/month with the four statistics and a validity flag for each."""
    d = daily.copy()
    d["date"] = pd.to_datetime(d["date"])
    d["year"], d["month"] = d["date"].dt.year, d["date"].dt.month
    d["mid"] = (d["tmax_c"] + d["tmin_c"]) / 2.0          # NaN unless both exist
    g = d.groupby(["city", "year", "month"])
    out = g.agg(tmax_mean=("tmax_c", "mean"), n_tmax=("tmax_c", "count"),
                tmin_mean=("tmin_c", "mean"), n_tmin=("tmin_c", "count"),
                tmean_mid=("mid", "mean"), n_tmean=("mid", "count"),
                prcp_daily_mean=("prcp_mm", "mean"), n_prcp=("prcp_mm", "count")).reset_index()
    out["days_in_month"] = pd.to_datetime(
        {"year": out["year"], "month": out["month"], "day": 1}).dt.days_in_month   # works in pandas 2 and 3
    out["prcp_month_mm"] = out["prcp_daily_mean"] * out["days_in_month"]
    need = np.ceil(min_fraction * out["days_in_month"])
    for col, n in [("tmax_mean", "n_tmax"), ("tmin_mean", "n_tmin"), ("tmean_mid", "n_tmean"), ("prcp_month_mm", "n_prcp")]:
        out.loc[out[n] < need, col] = np.nan                 # not enough days: the month is not valid
    return out.drop(columns=["prcp_daily_mean"])


def climatology(monthly: pd.DataFrame, source: str, periods, min_years: int = MIN_YEARS) -> pd.DataFrame:
    """Normals per source / city / period / month / variable from valid months only."""
    rows = []
    for (p0, p1) in sorted(set(periods)):
        sub = monthly[(monthly["year"] >= p0) & (monthly["year"] <= p1)]
        for var, (_, col, unit) in VARIABLES.items():
            g = sub.dropna(subset=[col]).groupby(["city", "month"])[col].agg(["mean", "count"]).reset_index()
            first = sub.dropna(subset=[col]).groupby(["city", "month"])["year"].agg(["min", "max"]).reset_index()
            g = g.merge(first, on=["city", "month"])
            g.columns = ["city", "month_num", "value", "n_years", "first_year", "last_year"]
            g["value"] = np.where(g["n_years"] >= min_years, g["value"], np.nan)
            g["variable"], g["unit"], g["source"] = var, unit, source
            g["period_start"], g["period_end"] = p0, p1
            rows.append(g)
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    return out[["source", "city", "period_start", "period_end", "month_num", "variable", "unit", "value", "n_years",
                "first_year", "last_year"]]


def complete_grid(clim: pd.DataFrame, cities, periods) -> pd.DataFrame:
    """Add the combinations that have NO valid month at all (value empty, n_years 0), so that a city
    with no data in a period (Cairo in NOAA after 1957) shows up as an explicit gap, not as a missing row."""
    keys = pd.MultiIndex.from_product([sorted(set(clim["source"])), sorted(cities), sorted(set(periods)),
                                       range(1, 13), list(VARIABLES)],
                                      names=["source", "city", "period", "month_num", "variable"]).to_frame(index=False)
    keys["period_start"] = keys["period"].map(lambda p: p[0])
    keys["period_end"] = keys["period"].map(lambda p: p[1])
    keys = keys.drop(columns="period")
    merged = keys.merge(clim, on=["source", "city", "period_start", "period_end", "month_num", "variable"], how="left")
    merged["n_years"] = merged["n_years"].fillna(0).astype(int)
    merged["unit"] = merged["variable"].map({v: u[2] for v, u in VARIABLES.items()})
    return merged


# ----------------------------------------------------------------------------- comparison
def table_periods(wiki: pd.DataFrame, assumed=ASSUMED_PERIOD) -> pd.DataFrame:
    t = wiki[["city", "table_index", "table_title", "period_start", "period_end", "is_primary_table"]].drop_duplicates(
        ["city", "table_index"]).copy()
    t["period_assumed"] = t["period_start"].isna() | t["period_end"].isna()
    t["cmp_start"] = t["period_start"].fillna(assumed[0]).astype(int)
    t["cmp_end"] = t["period_end"].fillna(assumed[1]).astype(int)
    return t


def build_comparison(wiki: pd.DataFrame, clim: pd.DataFrame, point_types: dict) -> pd.DataFrame:
    tabs = table_periods(wiki)
    wiki = wiki.merge(tabs[["city", "table_index", "cmp_start", "cmp_end", "period_assumed"]], on=["city", "table_index"], validate="many_to_one")
    parts = []
    for var, (wcol, _, unit) in VARIABLES.items():
        if wcol not in wiki.columns:
            continue
        w = wiki[["city", "table_index", "table_title", "is_primary_table", "month", "month_num", "cmp_start", "cmp_end",
                  "period_assumed", wcol]].rename(columns={wcol: "wiki_value", "cmp_start": "period_start",
                                                           "cmp_end": "period_end"})
        w["variable"], w["unit"] = var, unit
        for src, tag in (("NOAA", "noaa"), ("Open-Meteo", "open_meteo")):
            c = clim[(clim["source"] == src) & (clim["variable"] == var)][
                ["city", "period_start", "period_end", "month_num", "value", "n_years"]].rename(
                columns={"value": f"{tag}_value", "n_years": f"{tag}_n_years"})
            w = w.merge(c, on=["city", "period_start", "period_end", "month_num"], how="left", validate="many_to_one")
        parts.append(w)
    cmp_ = pd.concat(parts, ignore_index=True)
    cmp_["wiki_minus_noaa"] = cmp_["wiki_value"] - cmp_["noaa_value"]
    cmp_["wiki_minus_open_meteo"] = cmp_["wiki_value"] - cmp_["open_meteo_value"]
    cmp_["noaa_minus_open_meteo"] = cmp_["noaa_value"] - cmp_["open_meteo_value"]
    cmp_["open_meteo_point_type"] = cmp_["city"].map(point_types)

    def flags(r):
        f = []
        if r["period_assumed"]:
            f.append("period_assumed_no_period_in_wikipedia_title")
        if pd.isna(r["wiki_value"]):
            f.append("no_wikipedia_value")
        if r["noaa_n_years"] == 0:
            f.append("no_noaa_data_in_period")
        elif pd.isna(r["noaa_value"]):
            f.append(f"noaa_fewer_than_{MIN_YEARS}_valid_years")
        if pd.isna(r["open_meteo_value"]):
            f.append("no_open_meteo_value")
        return ";".join(f)

    cmp_["flags"] = cmp_.apply(flags, axis=1)
    cmp_["month_num"] = cmp_["month_num"].astype(int)
    order = ["city", "table_index", "is_primary_table", "period_start", "period_end", "period_assumed", "month",
             "month_num", "variable", "unit", "wiki_value", "noaa_value", "noaa_n_years", "open_meteo_value",
             "open_meteo_n_years", "wiki_minus_noaa", "wiki_minus_open_meteo", "noaa_minus_open_meteo",
             "open_meteo_point_type", "flags", "table_title"]
    return cmp_[order].sort_values(["city", "table_index", "variable", "month_num"]).reset_index(drop=True)


def _metrics(a: pd.Series, b: pd.Series) -> dict:
    ok = a.notna() & b.notna()
    n = int(ok.sum())
    if n == 0:
        return {"n_months": 0, "bias": math.nan, "mae": math.nan, "rmse": math.nan, "max_abs_diff": math.nan,
                "correlation": math.nan}
    d = (a - b)[ok]
    corr = float(np.corrcoef(a[ok], b[ok])[0, 1]) if n >= 3 and a[ok].std() > 0 and b[ok].std() > 0 else math.nan
    return {"n_months": n, "bias": float(d.mean()), "mae": float(d.abs().mean()), "rmse": float(np.sqrt((d ** 2).mean())),
            "max_abs_diff": float(d.abs().max()), "correlation": corr}


def summarise(cmp_: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (city, tidx, var), g in cmp_.groupby(["city", "table_index", "variable"]):
        base = {"city": city, "table_index": tidx, "is_primary_table": bool(g["is_primary_table"].iloc[0]),
                "variable": var, "unit": g["unit"].iloc[0], "period": f"{g['period_start'].iloc[0]}-{g['period_end'].iloc[0]}",
                "period_assumed": bool(g["period_assumed"].iloc[0]), "open_meteo_point_type": g["open_meteo_point_type"].iloc[0]}
        for label, col in (("wiki_vs_noaa", "noaa_value"), ("wiki_vs_open_meteo", "open_meteo_value"),
                           ("noaa_vs_open_meteo", None)):
            if label == "noaa_vs_open_meteo":
                m = _metrics(g["noaa_value"], g["open_meteo_value"])
            else:
                m = _metrics(g["wiki_value"], g[col])
            rows.append({**base, "comparison": label, **m})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- figures
def make_figures(cmp_: pd.DataFrame, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    prim = cmp_[cmp_["is_primary_table"].astype(str) == "True"]
    cities = [c for c in ["Cairo", "Alexandria", "Mansoura", "Aswan", "Luxor", "Hurghada"] if c in set(prim["city"])]
    saved = []
    for kind, title, ylabel in (("temperature", "Monthly mean daily max / min temperature", "Temperature (degC)"),
                                ("prcp", "Monthly precipitation total", "Precipitation (mm per month)")):
        fig, axes = plt.subplots(2, 3, figsize=(15, 8), sharex=True)
        for ax, city in zip(axes.ravel(), cities):
            g = prim[prim["city"] == city]
            if kind == "temperature":
                for var, ls in (("tmax", "-"), ("tmin", "--")):
                    gv = g[g["variable"] == var].set_index("month_num").sort_index()
                    frame = pd.DataFrame({f"Wikipedia {var}": gv["wiki_value"], f"NOAA {var}": gv["noaa_value"],
                                          f"Open-Meteo {var}": gv["open_meteo_value"]})
                    frame.plot(ax=ax, style=[f"{ls}o", f"{ls}s", f"{ls}^"], color=["tab:red", "tab:green", "tab:blue"],
                               markersize=3, legend=False)
            else:
                gv = g[g["variable"] == "prcp"].set_index("month_num").sort_index()
                pd.DataFrame({"Wikipedia": gv["wiki_value"], "NOAA": gv["noaa_value"],
                              "Open-Meteo": gv["open_meteo_value"]}).plot.bar(ax=ax, legend=False, width=0.8,
                                                                              color=["tab:red", "tab:green", "tab:blue"])
            per = f"{g['period_start'].iloc[0]}-{g['period_end'].iloc[0]}" + (" (assumed)" if g["period_assumed"].iloc[0] else "")
            ax.set_title(f"{city}  [{per}]")
            ax.set_xlabel("Month (1 = January)")
            ax.set_ylabel(ylabel)
            ax.set_xticks(range(1, 13) if kind == "temperature" else range(12))
            ax.set_xticklabels(range(1, 13), rotation=0)
            ax.grid(alpha=0.3)
        for ax in axes.ravel()[len(cities):]:
            ax.axis("off")
        h, l = axes.ravel()[0].get_legend_handles_labels()
        fig.legend(h, l, loc="lower center", ncol=6, fontsize=8)
        fig.suptitle(f"{title}: Wikipedia vs NOAA vs Open-Meteo (same years; empty line = no valid data)")
        fig.tight_layout(rect=(0, 0.05, 1, 0.95))
        path = out_dir / f"wikipedia_vs_sources_{kind}.png"
        fig.savefig(path, dpi=130)
        plt.close(fig)
        saved.append(path)
    return saved


# ----------------------------------------------------------------------------- report
def md_table(df: pd.DataFrame) -> str:
    """Plain pipe table (no 'tabulate' dependency)."""
    if df.empty:
        return "_(none)_"
    cols = list(df.columns)
    fmt = lambda v: "" if pd.isna(v) else (f"{v:.2f}" if isinstance(v, float) else str(v))
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def write_report(path: Path, cmp_: pd.DataFrame, summ: pd.DataFrame, params: dict, coverage: pd.DataFrame):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L = [f"# Wikipedia vs NOAA vs Open-Meteo (monthly normals)", "",
         f"_Auto-generated by `src/integration/compare_wikipedia.py` on {now}. Do not edit by hand._", "",
         "## Parameters", ""]
    L += [f"- {k}: {v}" for k, v in params.items()]
    L += ["", "## How the monthly normals were built", "",
          "- Daily data -> one value per city/year/month; a month is valid only if enough days have a value.",
          "- Normal = mean of valid months over the **same years as the Wikipedia table** (period from its title).",
          "- A normal with too few valid years stays empty and is flagged; nothing is filled in.",
          "- `tmean` here is the mid-range (tmax+tmin)/2; Wikipedia's 'Daily mean' may be computed differently.",
          "- Precipitation: mean daily value of the valid days x days in the month.", "",
          "## Coverage: how many of the 12 months could be compared", ""]
    cov = coverage.copy()
    L.append(md_table(cov))
    L += ["", "## Agreement (primary table of each city)", ""]
    prim = summ[summ["is_primary_table"]].copy()
    for var in VARIABLES:
        L += [f"### {var} ({VARIABLES[var][2]})", ""]
        sub = prim[(prim["variable"] == var) & (prim["comparison"] != "noaa_vs_open_meteo")][
            ["city", "period", "comparison", "n_months", "bias", "mae", "rmse", "correlation"]].round(2)
        L.append(md_table(sub))
        L.append("")
    L += ["`bias` = Wikipedia minus the other source. `n_months` = months where both values exist.", "",
          "## Rows that could not be compared", ""]
    gaps = cmp_[cmp_["flags"] != ""].groupby(["city", "table_index", "flags"]).size().reset_index(name="rows")
    L.append(md_table(gaps))
    L += ["", "## Always read before using these numbers", "",
          "- Open-Meteo is a reanalysis grid cell (about 25 km), not a station; NOAA is a station that may be far from the city centre (Cairo = Helwan, Luxor = a point about 58 km away).",
          "- Tables without a period in the title (usually Climate-Data.org) are compared with an ASSUMED period; see `period_assumed`.",
          "- A NOAA station whose record ends before the table's years (Cairo/Helwan ends in 1957) has no comparison at all.",
          "- Precipitation is rare and local in Egypt; small absolute differences can be large relative differences."]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--min-valid-day-fraction", type=float, default=MIN_VALID_DAY_FRACTION)
    ap.add_argument("--min-years", type=int, default=MIN_YEARS)
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--root", default=None, help="project root (default: the folder that contains src/)")
    args = ap.parse_args(argv)
    global ROOT, PROC, REPORTS, FIGURES, LOG, SOURCES
    if args.root:
        ROOT = Path(args.root).resolve()
        PROC, REPORTS = ROOT / "data/interim", ROOT / "reports"
        FIGURES, LOG = REPORTS / "figures", ROOT / "logs/pipeline.log"
        SOURCES = {"NOAA": PROC / "noaa_daily_cleaned.csv", "Open-Meteo": PROC / "open_meteo_daily.csv"}
    setup_logging()

    wiki_path = PROC / "wikipedia_climate_monthly.csv"
    for p in [wiki_path, *SOURCES.values()]:
        if not p.exists():
            raise FileNotFoundError(f"{p} not found. Run the earlier steps first (see README.md).")
    wiki = pd.read_csv(wiki_path)
    tabs = table_periods(wiki)
    periods = set(STANDARD_PERIODS) | set(zip(tabs["cmp_start"], tabs["cmp_end"]))

    all_clim, point_types = [], {}
    for src, path in SOURCES.items():
        daily = pd.read_csv(path, parse_dates=["date"])
        if src == "Open-Meteo":
            point_types = daily.drop_duplicates("city").set_index("city")["point_type"].to_dict()
        logging.info("%s: %d daily rows, %d cities", src, len(daily), daily["city"].nunique())
        monthly = monthly_stats(daily, args.min_valid_day_fraction)
        clim = climatology(monthly, src, periods, args.min_years)
        all_clim.append(clim)
    clim = pd.concat(all_clim, ignore_index=True)
    clim = complete_grid(clim, set(wiki["city"]), periods)

    out_clim = clim.copy()
    out_clim["month"] = out_clim["month_num"].map(lambda m: MONTHS[int(m) - 1])
    out_clim.sort_values(["source", "city", "period_start", "variable", "month_num"]).to_csv(
        PROC / "monthly_climatology_noaa_open_meteo.csv", index=False)

    cmp_ = build_comparison(wiki, clim, point_types)
    summ = summarise(cmp_)
    cmp_.to_csv(PROC / "wikipedia_vs_sources_monthly.csv", index=False)
    REPORTS.mkdir(parents=True, exist_ok=True)
    summ.to_csv(REPORTS / "wikipedia_comparison_by_city.csv", index=False)

    prim = cmp_[cmp_["is_primary_table"].astype(str) == "True"]
    coverage = (prim[prim["variable"].isin(["tmax", "tmin", "prcp"])]
                .groupby(["city", "variable"]).agg(period=("period_start", lambda s: f"{s.iloc[0]}-{prim.loc[s.index[0], 'period_end']}"),
                                                    wikipedia=("wiki_value", "count"), noaa=("noaa_value", "count"),
                                                    open_meteo=("open_meteo_value", "count")).reset_index())
    params = {"min valid-day fraction per month": args.min_valid_day_fraction, "min valid years per normal": args.min_years,
              "assumed period (tables without one)": f"{ASSUMED_PERIOD[0]}-{ASSUMED_PERIOD[1]}",
              "wikipedia tables compared": len(tabs), "rows in wikipedia_vs_sources_monthly.csv": len(cmp_)}
    write_report(REPORTS / "wikipedia_comparison_report.md", cmp_, summ, params, coverage)
    if not args.no_figures:
        for p in make_figures(cmp_, FIGURES):
            logging.info("Saved figure %s", p.relative_to(ROOT).as_posix())
    logging.info("Comparison done: %d rows, %d summary rows", len(cmp_), len(summ))
    print(coverage.to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
