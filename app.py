"""Streamlit dashboard for Egyptian Cities Climate History.
Run from the project root: streamlit run app.py
The dashboard reads published/interim artifacts and can rebuild the offline pipeline.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
FINAL = DATA / "final"
INTERIM = DATA / "interim"
RAW = DATA / "raw"

//

st.set_page_config(page_title="Egypt Climate History", page_icon="🌍", layout="wide", initial_sidebar_state="expanded")

# ---------- Styling ----------
st.markdown("""
<style>
:root { --ink:#e8edf5; --muted:#9aa8ba; --panel:#111c2d; --line:#25364c; --accent:#55c2b5; }
.stApp { background: radial-gradient(ellipse at 15% 0%, #172b42 0%, #0b1220 45%, #090f1a 100%); color:var(--ink); }
[data-testid="stSidebar"] { background:#0d1726; border-right:1px solid #26384d; }
[data-testid="stMetric"] { background:linear-gradient(145deg,#14243a,#101a2b); border:1px solid #2a3d53; padding:16px 18px; border-radius:14px; }
[data-testid="stMetricValue"] { color:#f4f7fb; }
[data-testid="stMetricLabel"] { color:#a9b8c9; }
.block-container { padding-top:1.5rem; padding-bottom:3rem; max-width:1500px; }
.hero { padding:26px 30px; border:1px solid #2a4057; border-radius:18px; background:linear-gradient(110deg,rgba(24,53,76,.95),rgba(16,29,47,.9)); margin-bottom:20px; }
.hero h1 { margin:0; color:#f4f8fc; font-size:2.1rem; }
.hero p { color:#b6c7d8; margin:.45rem 0 0; }
.section-note { color:#a9b8c9; font-size:.92rem; }
[data-testid="stDataFrame"] { border:1px solid #2a3d53; border-radius:10px; }
.stButton>button { border-radius:9px; border:1px solid #3c7f83; background:#174b50; color:white; }
.stButton>button:hover { border-color:#72d4c4; color:white; }
hr { border-color:#293b50; }
</style>
""", unsafe_allow_html=True)

@st.cache_data(show_spinner=False)
def load_csv(path_str: str, mtime: float | None = None) -> pd.DataFrame:
    p = Path(path_str)
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p, low_memory=False)

@st.cache_data(show_spinner=False)
def load_text(path_str: str, mtime: float | None = None) -> str:
    p = Path(path_str)
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else "Not available yet."

def csv(name: str, folder: Path = FINAL) -> pd.DataFrame:
    p = folder / name
    return load_csv(str(p), p.stat().st_mtime if p.exists() else None)

def report(name: str) -> str:
    p = REPORTS / name
    return load_text(str(p), p.stat().st_mtime if p.exists() else None)

def download_df(df: pd.DataFrame, label: str, filename: str, key: str):
    if not df.empty:
        st.download_button(label, df.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key)

def md_download(path: Path, label: str, key: str):
    if path.exists():
        st.download_button(label, path.read_bytes(), path.name, "text/markdown", key=key)

def raw_audit() -> pd.DataFrame:
    manifest_path = RAW / "MANIFEST.csv"
    if not manifest_path.exists():
        return pd.DataFrame()
    m = pd.read_csv(manifest_path)
    out=[]
    for _, r in m.iterrows():
        rel = str(r["file"]).replace("\\", "/")
        p = ROOT / rel
        exists = p.is_file()
        actual = hashlib.sha256(p.read_bytes()).hexdigest() if exists else ""
        expected = str(r.get("sha256", ""))
        out.append({"file":rel,"exists":exists,"hash_matches":exists and actual == expected,"expected_sha256":expected,"actual_sha256":actual})
    return pd.DataFrame(out)

def fmt_int(x):
    try: return f"{int(x):,}"
    except Exception: return "—"

# ---------- Load data ----------
final = csv("egyptian_cities_climate_history.csv")
yearly = csv("yearly_climate_summary.csv")
monthly = csv("monthly_climate_summary.csv")
hot = csv("extreme_heat_days_cairo_aswan.csv")
dictionary = csv("data_dictionary.csv")
noaa = csv("noaa_daily_cleaned.csv", INTERIM)
openmeteo = csv("open_meteo_daily.csv", INTERIM)
wiki = csv("wikipedia_climate_monthly.csv", INTERIM)
validation = csv("validation_checks.csv", REPORTS)
reconciliation = csv("row_reconciliation.csv", REPORTS)
stations = csv("final_noaa_station_selection.csv", REPORTS)
source_compare = csv("source_comparison_by_city.csv", REPORTS)
missing_station = csv("noaa_missing_summary_by_station.csv", REPORTS)

if final.empty:
    st.error("Final dataset is missing. Run `python -m src.pipeline` from the project folder first.")
    st.stop()

# Sidebar controls
with st.sidebar:
    st.markdown("## 🌍 Climate Lab")
    st.caption("Egyptian Cities Climate History")
    page = st.radio("Workspace", ["Overview", "Climate Explorer", "Extreme Heat", "Source Comparison", "Data Quality", "Integration", "Validation & Provenance", "Pipeline & Reports", "Downloads & Dictionary"], label_visibility="collapsed")
    st.divider()
    city_options = sorted(final["city"].dropna().unique().tolist())
    selected_cities = st.multiselect("Cities", city_options, default=city_options)
    source_options = sorted(final["source"].dropna().unique().tolist())
    selected_sources = st.multiselect("Data sources", source_options, default=source_options)
    st.caption("Filters apply to the climate views. Audit pages show full project evidence.")
    st.divider()
    if st.button("↻ Rebuild pipeline from saved raw data", use_container_width=True):
        st.session_state["run_pipeline"] = True
    if st.session_state.get("run_pipeline"):
        with st.spinner("Rebuilding all stages offline from the raw snapshots…"):
            proc = subprocess.run([sys.executable, "-m", "src.pipeline"], cwd=ROOT, capture_output=True, text=True)
        st.session_state["run_pipeline"] = False
        st.cache_data.clear()
        if proc.returncode == 0:
            st.success("Pipeline completed. Refreshing dashboard…")
            st.rerun()
        else:
            st.error(f"Pipeline exited with code {proc.returncode}.")
            st.code((proc.stdout + "\n" + proc.stderr)[-7000:])

filtered = final[final["city"].isin(selected_cities) & final["source"].isin(selected_sources)].copy()
filtered["date"] = pd.to_datetime(filtered["date"], errors="coerce")

# ---------- Header ----------
st.markdown('<div class="hero"><h1>Egyptian Cities Climate History</h1><p>Daily climate records • 3 heterogeneous sources • 6 pipeline stages • Reproducible offline processing</p></div>', unsafe_allow_html=True)

if page == "Overview":
    st.subheader("Project at a glance")
    total = len(final)
    city_count = final.city.nunique()
    years_span = f"{pd.to_datetime(final.date).dt.year.min()}–{pd.to_datetime(final.date).dt.year.max()}"
    n_noaa = int((final.source == "NOAA").sum())
    n_om = int((final.source == "Open-Meteo").sum())
    c1,c2,c3,c4,c5 = st.columns(5)
    c1.metric("Published rows", fmt_int(total))
    c2.metric("Cities", city_count)
    c3.metric("Coverage", years_span)
    c4.metric("NOAA rows", fmt_int(n_noaa))
    c5.metric("Open-Meteo rows", fmt_int(n_om))
    st.markdown("### Climate trends")
    y = yearly[(yearly.city.isin(selected_cities)) & (yearly.source.isin(selected_sources))].copy()
    if not y.empty:
        trend = y.pivot_table(index="year", columns="city", values="tmax_mean_c", aggfunc="mean").sort_index()
        st.line_chart(trend, y_label="Mean daily maximum temperature (°C)", x_label="Year", use_container_width=True)
    left,right = st.columns(2)
    with left:
        st.markdown("#### Daily maximum temperature distribution")
        st.caption("Distribution of valid TMAX observations in the filtered published data.")
        dist = filtered["tmax_c"].dropna()
        if not dist.empty:
            hist = pd.cut(dist, bins=24).value_counts(sort=False)
            hist.index = hist.index.astype(str)
            st.bar_chart(hist, y_label="Observations", x_label="Temperature interval (°C)")
    with right:
        st.markdown("#### Published rows by source")
        by_source = filtered.groupby("source").size().sort_values(ascending=False)
        st.bar_chart(by_source, y_label="Rows")
    st.markdown("### Project pipeline")
    stages = [("1 · Discovery", "Choose NOAA stations and evaluate the three sources."), ("2 · Integration", "Ingest cached NOAA, Open-Meteo and Wikipedia records; align keys."), ("3 · Cleaning", "Convert units, reject quality-flagged values, preserve missingness."), ("4 · Transformation", "Create tidy daily, monthly and yearly climate features."), ("5 · Validation", "Run schema, range, date, key, provenance and reconciliation checks."), ("6 · Publishing", "Write final datasets, reports, figures and this interactive dashboard.")]
    for title, desc in stages:
        st.markdown(f"**{title}** — {desc}")
    st.info("NOAA is station-observed data; Open-Meteo ERA5 is gridded reanalysis. They are kept as separate source rows rather than silently blended.")

elif page == "Climate Explorer":
    st.subheader("Daily and aggregated climate explorer")
    if filtered.empty:
        st.warning("No records match the selected filters.")
    else:
        years = pd.to_datetime(filtered.date).dt.year
        min_y, max_y = int(years.min()), int(years.max())
        yr_range = st.slider("Year range", min_y, max_y, (min_y, max_y))
        d = filtered[years.between(*yr_range)].copy()
        metric = st.selectbox("Metric", ["tmax_c", "tmin_c", "prcp_mm"], format_func=lambda x: {"tmax_c":"Daily maximum temperature (°C)","tmin_c":"Daily minimum temperature (°C)","prcp_mm":"Daily precipitation (mm)"}[x])
        grain = st.radio("Aggregation", ["Daily", "Monthly", "Yearly"], horizontal=True)
        if grain == "Daily":
            plotdata = d.groupby("date")[metric].mean().to_frame()
        elif grain == "Monthly":
            d["period"] = d.date.dt.to_period("M").astype(str)
            plotdata = d.groupby("period")[metric].mean().to_frame()
        else:
            d["period"] = d.date.dt.year
            plotdata = d.groupby("period")[metric].mean().to_frame()
        st.line_chart(plotdata, y=metric, y_label=metric, x_label=grain, use_container_width=True)
        st.markdown("#### Filtered records")
        st.dataframe(d.sort_values(["city","date","source"]).head(3000), use_container_width=True, hide_index=True)
        st.caption(f"Showing up to 3,000 of {len(d):,} filtered rows.")
        download_df(d, "Download filtered climate records", "filtered_climate_records.csv", "filtered_records")

elif page == "Extreme Heat":
    st.subheader("Extreme heat — days above 40 °C")
    st.caption("A hot day is counted only when a valid daily maximum temperature is above 40 °C.")
    h = hot[hot.city.isin([c for c in selected_cities if c in ["Cairo","Aswan"]]) & hot.source.isin(selected_sources)].copy()
    if not h.empty:
        h["year"] = pd.to_numeric(h.year, errors="coerce")
        hp = h.pivot_table(index="year", columns=["city","source"], values="days_above_40c", aggfunc="sum").sort_index()
        hp.columns = [f"{city} · {source}" for city, source in hp.columns]
        st.bar_chart(hp, y_label="Hot days per year", x_label="Year", use_container_width=True)
        st.dataframe(h.sort_values(["city","source","year"]), use_container_width=True, hide_index=True)
        download_df(h, "Download extreme-heat table", "extreme_heat_days.csv", "hot_download")
    else:
        st.warning("Select Cairo or Aswan and at least one available source in the sidebar.")
    st.markdown("#### Years flagged for incomplete TMAX coverage")
    if not yearly.empty:
        flagged = yearly[(yearly.city.isin(selected_cities)) & (yearly.source.isin(selected_sources)) & (yearly.tmax_too_many_missing == True)]
        st.dataframe(flagged[["city","source","year","tmax_missing_days","tmax_observed_days","tmax_too_many_missing"]], use_container_width=True, hide_index=True)

elif page == "Source Comparison":
    st.subheader("Compare NOAA stations with Open-Meteo ERA5")
    st.markdown("NOAA station observations and ERA5 grid estimates are different measurement products. Paired dates are compared; neither source is automatically treated as ground truth.")
    comp = source_compare[source_compare.city.isin(selected_cities)] if not source_compare.empty else source_compare
    if not comp.empty:
        metric = st.selectbox("Variable", sorted(comp.variable.unique()), format_func=lambda x: {"tmax_c":"Maximum temperature","tmin_c":"Minimum temperature","prcp_mm":"Precipitation"}.get(x,x))
        cc = comp[comp.variable == metric].set_index("city")
        st.dataframe(cc, use_container_width=True)
        st.bar_chart(cc[["mean_difference_noaa_minus_open_meteo","mean_absolute_difference"]], y_label="Difference (°C or mm)")
        st.caption("Mean difference is NOAA minus Open-Meteo; MAE is the mean absolute paired difference.")
    st.markdown("#### Wikipedia long-term monthly averages")
    if not wiki.empty:
        wcity = st.selectbox("Wikipedia city", sorted(wiki.city.dropna().unique()))
        wc = wiki[wiki.city == wcity]
        st.dataframe(wc, use_container_width=True, hide_index=True)
        download_df(wc, "Download Wikipedia monthly comparison source", f"{wcity.lower()}_wikipedia_monthly.csv", "wiki_city_dl")
    else:
        st.warning("Wikipedia monthly data file is not available.")

elif page == "Data Quality":
    st.subheader("Profiling, missingness and cleaning decisions")
    q1,q2,q3 = st.columns(3)
    q1.metric("NOAA accepted daily rows", fmt_int(len(noaa)))
    q2.metric("Open-Meteo daily rows", fmt_int(len(openmeteo)))
    q3.metric("Rejected files", fmt_int(len(list((DATA/"rejected").glob("*.csv")))))
    st.markdown("#### Missingness by NOAA station and element")
    if not missing_station.empty:
        ms = missing_station[missing_station.city.isin(selected_cities)]
        st.dataframe(ms, use_container_width=True, hide_index=True)
        if not ms.empty:
            pivot = ms.pivot_table(index="city", columns="element", values="missing_percent", aggfunc="mean")
            st.bar_chart(pivot, y_label="Missing observations (%)")
    st.markdown("#### Cleaning change log")
    changelog = csv("cleaning_changelog.csv", REPORTS)
    if not changelog.empty:
        st.dataframe(changelog, use_container_width=True, hide_index=True)
        download_df(changelog, "Download cleaning changelog", "cleaning_changelog.csv", "changelog_dl")
    st.markdown("#### Data quality report")
    st.markdown(report("data_quality_report.md"))
    st.markdown("#### Rejected records")
    rejected_files = sorted((DATA/"rejected").glob("*.csv"))
    if rejected_files:
        choice = st.selectbox("Rejected file", rejected_files, format_func=lambda p:p.name)
        rejected_df = load_csv(str(choice), choice.stat().st_mtime)
        st.dataframe(rejected_df.head(500), use_container_width=True, hide_index=True)
        download_df(rejected_df, "Download selected rejected rows", choice.name, "reject_dl")

elif page == "Integration":
    st.subheader("Integration and reconciliation")
    if not reconciliation.empty:
        st.markdown("#### Raw → rejected + kept")
        st.dataframe(reconciliation, use_container_width=True, hide_index=True)
        st.bar_chart(reconciliation.set_index("source")[["raw","rejected","kept"]], y_label="Rows")
    st.markdown("#### NOAA station coverage")
    if not stations.empty:
        st.dataframe(stations, use_container_width=True, hide_index=True)
    st.markdown("#### Merge and source integration report")
    st.markdown(report("integration_report.md"))
    st.markdown("#### Wikipedia comparison report")
    st.markdown(report("wikipedia_comparison_report.md"))

elif page == "Validation & Provenance":
    st.subheader("Validation checks")
    if not validation.empty:
        passed = int(validation.passed.astype(str).str.lower().isin(["true","1"]).sum())
        failed = len(validation)-passed
        a,b,c = st.columns(3)
        a.metric("Total checks", len(validation))
        b.metric("Passed", passed)
        c.metric("Failed / flagged", failed)
        st.dataframe(validation, use_container_width=True, hide_index=True)
    st.markdown("#### Raw file integrity — SHA-256")
    audit = raw_audit()
    if not audit.empty:
        ok = int(audit.hash_matches.sum())
        x,y,z = st.columns(3)
        x.metric("Manifest files", len(audit))
        y.metric("Hashes match", ok)
        z.metric("Missing / changed", len(audit)-ok)
        st.dataframe(audit[["file","exists","hash_matches"]], use_container_width=True, hide_index=True)
        if not audit.hash_matches.all():
            st.error("Raw snapshot integrity check failed. Do not edit raw files; restore the original snapshot or investigate before rerunning.")
        else:
            st.success("All files listed in the NOAA manifest match their recorded SHA-256 hashes.")
    st.markdown("#### Validation report")
    st.markdown(report("validation_report.md"))
    st.markdown("#### Wikipedia validation")
    st.markdown(report("wikipedia_validation_report.md"))
    st.markdown("#### Provenance audit")
    prov = csv("provenance_audit.csv", REPORTS)
    if not prov.empty: st.dataframe(prov, use_container_width=True, hide_index=True)

elif page == "Pipeline & Reports":
    st.subheader("Pipeline execution and generated reports")
    st.info("The pipeline rebuilds from saved raw snapshots in offline mode. It first verifies the manifest hashes; it does not download fresh data.")
    st.code("python -m src.pipeline", language="bash")
    st.markdown("Use the **Rebuild pipeline** button in the sidebar to execute the same command from this dashboard.")
    log_path = ROOT / "logs/pipeline.log"
    if log_path.exists():
        st.markdown("#### Latest pipeline log")
        st.code("\n".join(log_path.read_text(errors="replace").splitlines()[-100:]), language="text")
        st.download_button("Download pipeline.log", log_path.read_bytes(), "pipeline.log", "text/plain")
    st.markdown("#### Schedule and retry plan")
    st.markdown(report("../schedule.md"))
    st.markdown("#### Source evaluation")
    st.markdown(report("source_evaluation.md"))
    st.markdown("#### Visualization findings")
    st.markdown(report("visualization_notes.md"))
    st.markdown("#### Required six figures")
    figures = [
        ("figure1_yearly_tmax_by_city.png","Yearly average maximum temperature by city"),
        ("figure2_extreme_heat_days.png","Days above 40 °C for Cairo and Aswan"),
        ("figure3_cairo_wikipedia_comparison.png","Cairo monthly averages vs Wikipedia"),
        ("figure4_missingness_before_after.png","Missing values before and after cleaning"),
        ("figure5_tmax_distribution.png","TMAX distribution before and after cleaning"),
        ("figure6_merge_results.png","Main merge matched vs one-sided rows"),
    ]
    cols = st.columns(2)
    for i,(fn,caption) in enumerate(figures):
        p = REPORTS/"figures"/fn
        with cols[i%2]:
            st.markdown(f"**{i+1}. {caption}**")
            if p.exists(): st.image(str(p), use_container_width=True)
            else: st.warning(f"Missing figure: {fn}")

elif page == "Downloads & Dictionary":
    st.subheader("Published datasets and data dictionary")
    st.caption("Download the published files for offline analysis, reproducibility and defense questions.")
    for fn,label in [("egyptian_cities_climate_history.csv","Daily final dataset"),("yearly_climate_summary.csv","Yearly climate summary"),("monthly_climate_summary.csv","Monthly climate summary"),("extreme_heat_days_cairo_aswan.csv","Extreme heat days"),("data_dictionary.csv","Data dictionary")]:
        p = FINAL/fn
        if p.exists():
            st.download_button(f"⬇ {label} · {p.stat().st_size/1024/1024:.1f} MB", p.read_bytes(), fn, "text/csv", key=f"dl_{fn}")
    st.markdown("#### Data dictionary")
    st.dataframe(dictionary, use_container_width=True, hide_index=True)
    st.markdown("#### Complete project files")
    st.write("The project includes raw snapshots, interim data, rejected rows, final datasets, reports, source code, tests, logs and configuration. The zip archive is the complete submission folder.")

st.divider()
st.caption("DSC 412 · Data Wrangling · Winter 2026 | Dashboard reads pipeline outputs; notebooks are for exploration only.")
