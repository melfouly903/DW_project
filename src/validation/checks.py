"""Final-dataset validation (ERROR checks stop the run with exit code 2; WARNING checks describe the data)."""
import pandas as pd
from src.utils.settings import ROOT, CITIES, CONFIG, MAX_MISSING, LOCAL_TZ, REPORTS
from src.cleaning.general_cleaning import out_of_bounds, bounds_text

def validate(final,n,o,yearly,recon,hashes):
    checks=[]
    def add(name,passed,fail,severity,details): checks.append(dict(check_name=name,passed=bool(passed),failing_rows=int(fail),severity=severity,details=details))
    add("required_columns",set(["city","date","source","tmax_c","tmin_c","prcp_mm"]).issubset(final.columns),0 if set(["city","date","source","tmax_c","tmin_c","prcp_mm"]).issubset(final.columns) else 1,"ERROR","Final schema includes required fields")
    dt=pd.to_datetime(final.date,errors="coerce"); add("valid_dates",dt.notna().all(),dt.isna().sum(),"ERROR","Final date values parse as YYYY-MM-DD")
    utc=pd.to_datetime(final.date_utc_start,errors="coerce",utc=True)
    bad=utc.isna()|(utc.dt.tz_convert(LOCAL_TZ).dt.strftime("%Y-%m-%d")!=final.date)
    add("utc_start_matches_local_date",not bad.any(),bad.sum(),"ERROR",f"date_utc_start is a valid UTC instant inside local day `date` ({LOCAL_TZ})")
    add("valid_city_names",final.city.isin(CITIES).all(),(~final.city.isin(CITIES)).sum(),"ERROR","Only six project cities are permitted")
    bad=final.tmin_c.notna()&final.tmax_c.notna()&(final.tmin_c>final.tmax_c); add("tmin_not_above_tmax",not bad.any(),bad.sum(),"ERROR","TMIN <= TMAX when both are present")
    bad=out_of_bounds(final); add("temperature_bounds",not bad.any(),bad.sum(),"ERROR",bounds_text())
    bad=final.prcp_mm<0; add("precipitation_not_negative",not bad.any(),bad.sum(),"ERROR","PRCP >= 0 when present")
    r=CONFIG["date_range"]; bad=(dt[final.source=="Open-Meteo"]<r["start"])|(dt[final.source=="Open-Meteo"]>r["end"])
    add("open_meteo_dates_in_window",not bad.any(),bad.sum(),"ERROR",f"{r['start']}..{r['end']}")
    expected=len(pd.date_range(r["start"],r["end"]))*len(CITIES)
    add("open_meteo_no_missing_city_days",len(o)==expected,abs(expected-len(o)),"ERROR",f"expected {expected} city-days, got {len(o)}")
    dup=final.duplicated(["city","date","source"]); add("unique_source_city_date",not dup.any(),dup.sum(),"ERROR","No unexplained duplicate source-city-date keys")
    add("noaa_raw_reconciliation",recon.slots_reconcile.all(),(~recon.slots_reconcile).sum(),"ERROR","Every raw value slot is missing, rejected or accepted (noaa_row_reconciliation.csv)")
    nfinal=final[final.source=="NOAA"]; add("noaa_row_accounting",len(nfinal)==len(n),abs(len(nfinal)-len(n)),"ERROR",f"NOAA final rows={len(nfinal)}; rebuilt NOAA rows={len(n)}")
    flagged=int((yearly.tmax_too_many_missing|yearly.tmin_too_many_missing|yearly.prcp_too_many_missing).sum())
    add("years_with_too_many_missing_days",flagged==0,flagged,"WARNING",f"City/source/years over {MAX_MISSING:.0%} missing in any variable; flagged in yearly_climate_summary.csv")
    # merge one-to-one after key unique
    add("merge_cardinality",not n.duplicated(["city","date"]).any() and not o.duplicated(["city","date"]).any(),n.duplicated(["city","date"]).sum()+o.duplicated(["city","date"]).sum(),"ERROR","Source city/date keys unique before outer merge")
    add("raw_manifest_hashes",all(x["hash_matches"] for x in hashes),sum(not x["hash_matches"] for x in hashes),"ERROR","Hash verification results in provenance_audit.csv")
    required=["data/final/egyptian_cities_climate_history.csv","data/final/data_dictionary.csv","reports/figures/figure1_yearly_tmax_by_city.png","reports/figures/figure2_extreme_heat_days.png","reports/figures/figure3_cairo_wikipedia_comparison.png","reports/figures/figure4_missingness_before_after.png","reports/figures/figure5_tmax_distribution.png","reports/figures/figure6_merge_results.png"]
    missing=[f for f in required if not (ROOT/f).exists()]
    add("required_outputs_exist",not missing,len(missing),"ERROR","Missing: "+", ".join(missing))
    pd.DataFrame(checks).to_csv(REPORTS/"validation_checks.csv",index=False)
    lines=["# Validation Report","",f"- Checks: {len(checks)}",f"- Passed: {sum(x['passed'] for x in checks)}",f"- Failed: {sum(not x['passed'] for x in checks)}","", "| Check | Result | Failing rows | Severity | Details |","|---|---:|---:|---|---|"]
    for c in checks: lines.append(f"| {c['check_name']} | {'PASS' if c['passed'] else 'FAIL'} | {c['failing_rows']} | {c['severity']} | {c['details']} |")
    lines+=["","A failed WARNING describes the data and does not stop the run; a failed ERROR gives exit code 2.",
            "Wikipedia table checks are in `wikipedia_validation_report.md`; merged-table checks are in `integration_report.md`."]
    (REPORTS/"validation_report.md").write_text("\n".join(lines),encoding="utf-8")
    return checks
