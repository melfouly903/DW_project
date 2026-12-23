"""Row counts before/after each merge, appended to the auto-generated integration report."""
import pandas as pd
from src.utils.settings import INTERIM, REPORTS

def finish_integration_report(n,o,final,counts):
    w=pd.read_csv(INTERIM/"wikipedia_vs_sources_monthly.csv")
    lines=["","","## Row counts before and after each merge","",
           "| Step | Left rows | Right rows | Result rows |","|---|---:|---:|---:|",
           f"| Stack NOAA + Open-Meteo (final dataset) | {len(n):,} | {len(o):,} | {len(final):,} |",
           f"| Outer join on city + date (one-to-one) | {len(n):,} | {len(o):,} | {int(counts.sum()):,} |",
           "","## Wikipedia comparison merge","",
           "- Keys: city, reference period, month (and variable). Cardinality: many-to-one, enforced in `compare_wikipedia.py`.",
           f"- Result rows: {len(w):,} (table x month x variable). A many-to-one left join adds no rows.",
           f"- Rows with a Wikipedia value: {w.wiki_value.notna().sum():,}; matched to a NOAA normal: {(w.wiki_value.notna()&w.noaa_value.notna()).sum():,}; to an Open-Meteo normal: {(w.wiki_value.notna()&w.open_meteo_value.notna()).sum():,}.",
           "","Interpretation of the source differences: `integration_findings.md`.",""]
    with open(REPORTS/"integration_report.md","a",encoding="utf-8") as fh: fh.write("\n".join(lines))
