"""Orchestration only. The logic lives in the modules imported below (one per pipeline stage).

    python -m src.pipeline      # offline; verifies raw hashes, rebuilds, cleans, transforms, plots, validates
"""
import subprocess, sys
from src.utils.settings import ROOT, CITIES, CONFIG, MAX_MISSING, BOUNDS, HOT_C
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from src.utils.logging_config import logger
from src.ingestion.provenance import digest, audit_manifests
from src.ingestion import open_meteo
from src.cleaning import noaa_cleaning
from src.cleaning.general_cleaning import clean_sources, finish_changelog, out_of_bounds, bounds_text
from src.transformation.transform import transform
from src.visualization.plots import plots, write_visualization_notes
from src.validation.checks import validate
from src.validation.quality_report import write_quality_report, row_reconciliation
from src.integration.report import finish_integration_report


def main():
    log=logger(); log.info("Pipeline started (offline mode; no network calls)")
    for d in ("data/interim","data/rejected","data/final","reports/figures"):
        (ROOT/d).mkdir(parents=True,exist_ok=True)
    hashes=audit_manifests(); log.info("Manifest rows audited: %s; hash mismatches: %s",len(hashes),sum(not x["hash_matches"] for x in hashes))
    broken=[x["file"] for x in hashes if not x["hash_matches"]]
    if broken or not hashes:
        log.error("Raw files missing or changed since the manifest; stopping: %s",broken)
        return 1
    # Rebuild both daily sources from the raw snapshots.
    recon=noaa_cleaning.rebuild(ROOT,CONFIG["cities"],MAX_MISSING)
    log.info("NOAA rebuilt from raw .dly: %s daily rows, %s quality-flag rejects",recon.final_daily_rows.sum(),recon.rejected_quality.sum())
    log.info("Open-Meteo rebuilt from raw JSON: %s rows",len(open_meteo.rebuild_from_cache()))
    # Person 3 offline path: scraper reads cached HTML only, then feature and comparison stages run locally.
    subprocess.run([sys.executable,"src/ingestion/wikipedia_scraper.py","--offline"],cwd=ROOT,check=True)
    subprocess.run([sys.executable,"src/features/text_features.py"],cwd=ROOT,check=True)
    subprocess.run([sys.executable,"src/validation/validate_wikipedia.py"],cwd=ROOT,check=True)
    log.info("Wikipedia cached-HTML processing completed offline")
    # Rebuild Person 2 source integration and preserve its dedicated validation report.
    subprocess.run([sys.executable,"src/integration/merge_sources.py"],cwd=ROOT,check=True)
    subprocess.run([sys.executable,"src/validation/validate_integration.py"],cwd=ROOT,check=True)
    combined,n,o,upstream=clean_sources(); log.info("Cleaned source rows: NOAA=%s Open-Meteo=%s",len(n),len(o))
    final,monthly,yearly,hot=transform(combined,n,o)
    subprocess.run([sys.executable,"src/integration/compare_wikipedia.py","--no-figures"],cwd=ROOT,check=True)
    facts=plots(final,yearly,hot,n,o)
    write_visualization_notes(facts)
    checks=validate(final,n,o,yearly,recon,hashes)
    write_quality_report(final,n,o,recon,yearly)
    finish_changelog(recon,n)
    finish_integration_report(n,o,final,facts["merge"])
    log.info("Pipeline finished; validation failures=%s",sum(not c["passed"] for c in checks))
    return 0 if not any((not c["passed"] and c["severity"]=="ERROR") for c in checks) else 2

if __name__=="__main__": raise SystemExit(main())
