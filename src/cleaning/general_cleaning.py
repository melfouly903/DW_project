"""General cleaning (both daily sources): invalid dates, physical bounds, TMIN > TMAX, duplicates, missing audit.

Missing values are kept and never imputed. Every rejected row is saved with its reason
(data/rejected/person4_rejected_records.csv) and every rule is logged in reports/cleaning_changelog.csv.
"""
import numpy as np
import pandas as pd
from src.utils.settings import ROOT, BOUNDS, INTERIM, REJECTED, REPORTS, VALUES
from src.transformation import date_transform

def out_of_bounds(d):
    return ((d.tmax_c.notna() & ~d.tmax_c.between(BOUNDS["tmax_min_c"],BOUNDS["tmax_max_c"])) |
            (d.tmin_c.notna() & ~d.tmin_c.between(BOUNDS["tmin_min_c"],BOUNDS["tmin_max_c"])))

def bounds_text():
    return f"TMAX [{BOUNDS['tmax_min_c']},{BOUNDS['tmax_max_c']}] C; TMIN [{BOUNDS['tmin_min_c']},{BOUNDS['tmin_max_c']}] C"

def clean_sources():
    noaa=pd.read_csv(INTERIM/"noaa_daily_cleaned.csv")
    om=pd.read_csv(INTERIM/"open_meteo_daily.csv")
    changelog=[]
    rejected=[]
    def process(df,source):
        df=df.copy()
        df["source"]=source
        before=len(df)
        df,bad=date_transform.normalise_dates(df)
        if len(bad): rejected.append(bad)
        for c in ["tmax_c","tmin_c","prcp_mm"]:
            if c not in df: df[c]=np.nan
            n=df[c].isna().sum()
            changelog.append({"step":f"{source} missing audit","column":c,"rule":"Retain missing values; do not impute","rows_affected":int(n),"before_example":"","after_example":"NaN retained"})
        # physical plausibility, broad bounds; do not reject missing values
        badtemp=df[out_of_bounds(df)].copy()
        if len(badtemp):
            badtemp["reject_reason"]="temperature_outside_documented_bounds"; badtemp["processing_stage"]="general_cleaning"; rejected.append(badtemp)
            df=df.drop(index=badtemp.index)
        changelog.append({"step":f"{source} physical bounds","column":"tmax_c/tmin_c","rule":bounds_text()+"; missing retained","rows_affected":len(badtemp),"before_example":"","after_example":"Out-of-range rows rejected"})
        impossible=df[df.tmax_c.notna() & df.tmin_c.notna() & (df.tmin_c>df.tmax_c)].copy()
        if len(impossible):
            impossible["reject_reason"]="tmin_exceeds_tmax"; impossible["processing_stage"]="general_cleaning"; rejected.append(impossible)
            df=df.drop(index=impossible.index)
        changelog.append({"step":f"{source} TMIN/TMAX","column":"tmin_c/tmax_c","rule":"Reject when both exist and TMIN > TMAX","rows_affected":len(impossible),"before_example":"","after_example":"Invalid pair rejected"})
        dup=df.duplicated(["city","date","source"],keep="first")
        if dup.any():
            x=df[dup].copy(); x["reject_reason"]="duplicate_source_city_date"; x["processing_stage"]="deduplication"; rejected.append(x)
            df=df[~dup]
        changelog.append({"step":f"{source} duplicate keys","column":"city/date/source","rule":"Keep first per source-city-date; sources are not duplicates","rows_affected":int(dup.sum()),"before_example":"","after_example":"Unique source-city-date"})
        return df
    n=process(noaa,"NOAA")
    o=process(om,"Open-Meteo")
    # retain identifiers; standardize required output columns
    for df in [n,o]:
        for c in ["station_id","station_name","latitude","longitude","point_type","model"]:
            if c not in df: df[c]=np.nan
    cols=["city","date","source","tmax_c","tmin_c","prcp_mm","station_id","station_name","latitude","longitude","point_type","model"]
    combined=pd.concat([n[cols],o[cols]],ignore_index=True)
    # Upstream NOAA long-form parser applied explicit GHCN quality-flag policy:
    # blank quality flag accepted; any nonblank quality flag rejected and preserved.
    qf=REJECTED/"noaa_rejected_quality_records.csv"
    qcount=0; qexamples=""
    if qf.exists():
        qdf=pd.read_csv(qf)
        qcount=len(qdf)
        qexamples=",".join(sorted(qdf.quality_flag.dropna().astype(str).unique())) if "quality_flag" in qdf else ""
    changelog.append({"step":"NOAA upstream quality-flag policy","column":"quality_flag","rule":"Accept blank quality flags; reject any nonblank GHCN quality flag; preserve rejected rows in noaa_rejected_quality_records.csv","rows_affected":qcount,"before_example":qexamples,"after_example":"Rejected records preserved; accepted long-form rows have blank quality_flag"})
    pd.DataFrame(changelog).to_csv(REPORTS/"cleaning_changelog.csv",index=False)
    if rejected:
        pd.concat(rejected,ignore_index=True,sort=False).to_csv(REJECTED/"person4_rejected_records.csv",index=False)
    else: pd.DataFrame(columns=cols+["reject_reason","processing_stage"]).to_csv(REJECTED/"person4_rejected_records.csv",index=False)
    # upstream rejected NOAA evidence copied and classified into single preserved register
    upstream=[]
    for fp in (REJECTED).glob("noaa_rejected_*.csv"):
        try:
            x=pd.read_csv(fp); x["upstream_rejection_file"]=fp.name; upstream.append(x)
        except Exception: pass
    return combined,n,o,upstream

def daily_before_cleaning(o):
    """Both sources as parsed from raw, BEFORE any rejection (NOAA flagged values included)."""
    values=pd.concat([pd.read_csv(INTERIM/"noaa_observations_long_accepted.csv",low_memory=False),
                      pd.read_csv(REJECTED/"noaa_rejected_quality_records.csv",low_memory=False),
                      pd.read_csv(REJECTED/"noaa_rejected_duplicate_observations.csv",low_memory=False)],ignore_index=True)
    noaa=values.pivot_table(index=["city","date"],columns="element",values="value",aggfunc="first").reset_index()
    noaa=noaa.rename(columns={"TMAX":"tmax_c","TMIN":"tmin_c","PRCP":"prcp_mm"})
    return pd.concat([noaa[["city","date",*VALUES]],o[["city","date",*VALUES]]],ignore_index=True)

def finish_changelog(recon,n):
    """Add the parsing steps and replace blank examples with real records from this run."""
    log=pd.read_csv(REPORTS/"cleaning_changelog.csv",dtype=str).fillna("")
    long=pd.read_csv(INTERIM/"noaa_observations_long_accepted.csv",nrows=1).iloc[0]
    bad=pd.read_csv(REJECTED/"noaa_rejected_quality_records.csv")
    wiki=pd.read_csv(INTERIM/"wikipedia_climate_long.csv")
    cell=wiki[wiki.value_metric.notna()&wiki.value_imperial.notna()].iloc[0]
    ext=wiki[wiki.element.str.startswith("monthly_extreme")]
    for i,row in log.iterrows():
        if row["step"].endswith("missing audit"):
            source=row["step"].split()[0]
            frame=n if source=="NOAA" else pd.read_csv(INTERIM/"open_meteo_daily.csv")
            gap=frame[frame[row["column"]].isna()]
            if len(gap):
                log.loc[i,"before_example"]=f"{gap.iloc[0]['city']} {str(gap.iloc[0]['date'])[:10]}: {row['column']} empty"
                log.loc[i,"after_example"]="still empty (not imputed)"
            else: log.loc[i,["before_example","after_example"]]="no missing values"
        elif row["rows_affected"]=="0": log.loc[i,["before_example","after_example"]]="no rows affected in this run"
        elif row["step"]=="NOAA upstream quality-flag policy":
            r=bad.iloc[0]
            log.loc[i,["step","before_example","after_example"]]=["NOAA quality-flag policy",f"{r.city} {r.date} {r.element}={r.value} flag {r.quality_flag}","moved to noaa_rejected_quality_records.csv"]
    extra=[("NOAA parse and unit conversion","TMAX/TMIN/PRCP","Fixed-width .dly slot to one value; tenths divided by 10",int(recon.parsed_values.sum()),f"{long.city} {long.date} {long.element} raw {long.raw_value}",f"{long.value}"),
           ("NOAA missing sentinel","all elements","-9999 is missing, not a number",int(recon.missing_sentinel.sum()),"-9999","no value"),
           ("Open-Meteo reshape","daily arrays","Parallel JSON lists paired into one row per city-day",len(pd.read_csv(INTERIM/"open_meteo_daily.csv")),"time[0], temperature_2m_max[0]","one row"),
           ("Wikipedia unit split","value","Separate the metric and imperial number in one cell",int((wiki.value_metric.notna()&wiki.value_imperial.notna()).sum()),str(cell.raw_text),f"{cell.value_metric} and {cell.value_imperial}"),
           ("Wikipedia label rule","element","Mean maximum/minimum are monthly extremes, kept apart from daily means",len(ext),str(ext.iloc[0].row_label) if len(ext) else "",str(ext.iloc[0].element) if len(ext) else "")]
    extra=pd.DataFrame(extra,columns=log.columns)
    pd.concat([extra,log],ignore_index=True).to_csv(REPORTS/"cleaning_changelog.csv",index=False)
