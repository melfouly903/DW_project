import unittest
from pathlib import Path
import pandas as pd
from src.pipeline import CITIES, digest, audit_manifests, clean_sources, transform, validate

class IntegratedPipelineTests(unittest.TestCase):
    def test_city_set(self):
        self.assertEqual(len(CITIES),6)
    def test_sha256(self):
        self.assertEqual(len(digest(Path("data/raw/MANIFEST.csv"))),64)
    def test_manifest_audit(self):
        results=audit_manifests()
        self.assertEqual(len(results),19)
        self.assertTrue(all(x["hash_matches"] for x in results))
    def test_final_outputs_exist(self):
        self.assertTrue(Path("data/final/egyptian_cities_climate_history.csv").exists())
        self.assertTrue(Path("data/final/data_dictionary.csv").exists())
    def test_noaa_mansoura_absent(self):
        n=pd.read_csv("data/interim/noaa_daily_cleaned.csv")
        self.assertNotIn("Mansoura",set(n.city))
    def test_source_separation(self):
        f=pd.read_csv("data/final/egyptian_cities_climate_history.csv",low_memory=False)
        self.assertEqual(set(f.source),{"NOAA","Open-Meteo"})
    def test_hot_days_valid_tmax_only(self):
        h=pd.read_csv("data/final/extreme_heat_days_cairo_aswan.csv")
        self.assertTrue((h.days_above_40c<=h.valid_tmax_days).all())
    def test_six_figures(self):
        figs=list(Path("reports/figures").glob("figure*.png"))
        self.assertEqual(len(figs),6)
    def test_wikipedia_koppen_cairo(self):
        w=pd.read_csv("data/interim/wikipedia_text_features.csv")
        self.assertEqual(w.loc[w.city=="Cairo","koppen_code"].iloc[0],"BWh")
    def test_wikipedia_daily_metric_not_monthly_extreme(self):
        w=pd.read_csv("data/interim/wikipedia_climate_monthly.csv")
        jan=w[(w.city=="Cairo")&(w.month=="Jan")].wiki_tmax_mean_c.iloc[0]
        self.assertAlmostEqual(jan,18.9,places=1)

if __name__=="__main__": unittest.main()
