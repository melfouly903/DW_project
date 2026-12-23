"""Provenance: SHA-256 fingerprints and the audit of every raw file against its manifest."""
import hashlib
import pandas as pd
from src.utils.settings import ROOT, REPORTS

def digest(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def audit_manifests():
    results=[]
    manifests=[("data/raw/MANIFEST.csv","file"),("data/raw/open_meteo/MANIFEST_open_meteo.csv","file"),
               ("data/raw/wikipedia/MANIFEST_wikipedia.csv","file")]
    for mf,col in manifests:
        path=ROOT/mf
        if not path.exists(): continue
        df=pd.read_csv(path)
        for _,r in df.iterrows():
            rel=str(r[col]).replace("\\","/")
            fp=ROOT/rel
            expected=str(r.get("sha256",""))
            if not expected or expected=="nan": continue
            actual=digest(fp) if fp.exists() else "MISSING"
            results.append({"manifest":mf,"file":rel,"exists":fp.exists(),"hash_matches":actual==expected,"expected_sha256":expected,"actual_sha256":actual})
    pd.DataFrame(results).to_csv(REPORTS/"provenance_audit.csv",index=False)
    return results
